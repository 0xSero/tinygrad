# zebin.py - load ocloc zebin kernels (.text + .ze_info) and build Xe2 compute batches for them with genxml.py.
from __future__ import annotations
import struct
from pathlib import Path
from typing import Any, TYPE_CHECKING
from tinygrad.runtime.support.intel_b70_genxml import pack
if TYPE_CHECKING: from tinygrad.runtime.support.intel_b70 import Buffer

def _scan_unquoted(s:str, stop:str) -> int:
  q = ""
  for i, ch in enumerate(s):
    if ch in ("'", '"') and (not q or q == ch): q = "" if q else ch
    elif ch == stop and not q and (stop != ":" or i + 1 == len(s) or s[i + 1] == " "): return i
  return -1

def _yaml(text:str) -> Any:
  """Minimal block-YAML reader for .ze_info (maps, '- ' lists, scalars, inline [a, b] lists, comments)."""
  lines: list[tuple[int, str]] = []
  for raw in text.splitlines():
    s = (raw[:c] if (c := _scan_unquoted(raw, "#")) >= 0 else raw).rstrip()
    if (st := s.strip()) and st not in ("---", "..."): lines.append((len(s) - len(s.lstrip(" ")), st))
  if not lines: return {}

  def scalar(s:str) -> Any:
    s = s.strip()
    if s.startswith("[") and s.endswith("]"): return [scalar(x) for x in s[1:-1].split(",") if x.strip()]
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'): return s[1:-1]
    if s in ("true", "false"): return s == "true"
    try: return int(s, 0)
    except ValueError: return s

  def block(i:int, ind:int) -> tuple[Any, int]:
    if lines[i][1].startswith("- "):
      items: list[Any] = []
      while i < len(lines) and lines[i][0] == ind and lines[i][1].startswith("- "):
        if _scan_unquoted(rest := lines[i][1][2:].lstrip(), ":") >= 0 or rest.startswith("- "):
          lines[i] = (ind + 2, rest)
          item, i = block(i, ind + 2)
        else: item, i = scalar(rest), i + 1
        items.append(item)
      return items, i
    out: dict[str, Any] = {}
    while i < len(lines) and lines[i][0] == ind:
      k, _, v = lines[i][1].partition(":")
      i += 1
      if v.strip(): out[k] = scalar(v)
      elif i < len(lines) and (lines[i][0] > ind or (lines[i][0] == ind and lines[i][1].startswith("- "))): out[k], i = block(i, lines[i][0])
      else: out[k] = None
    return out, i

  return block(0, lines[0][0])[0]

class Kernel:
  def __init__(self, path:str|Path, name:str):
    elf = Path(path).read_bytes()
    shoff = struct.unpack_from("<Q", elf, 0x28)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", elf, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", elf, shoff + i * shentsize) for i in range(shnum)]
    tab = secs[shstrndx]
    sec = {elf[tab[4] + s[0] : elf.index(0, tab[4] + s[0])].decode(): s for s in secs}
    body = lambda s: elf[s[4] : s[4] + s[5]]  # noqa: E731
    isa = bytearray(body(sec[f".text.{name}"]))
    if f".rela.text.{name}" in sec: raise NotImplementedError(f".rela.text.{name} relocations not supported yet")
    symtab, strtab = sec.get(".symtab"), sec.get(".strtab")
    if f".rel.text.{name}" in sec:
      assert symtab is not None and strtab is not None, f".rel.text.{name} requires .symtab and .strtab"
      rel = body(sec[f".rel.text.{name}"])
      for idx in range(len(rel) // 16):
        off, info = struct.unpack_from("<QQ", rel, 16 * idx)
        st_name = struct.unpack_from("<I", elf, symtab[4] + (info >> 32) * 24)[0]
        if (sym := elf[strtab[4] + st_name : elf.index(0, strtab[4] + st_name)].decode()) != "__INTEL_PATCH_CROSS_THREAD_OFFSET_OFF_R0":
          raise NotImplementedError(f"relocation {sym}")
        struct.pack_into("<I", isa, off, 0)  # cross-thread data starts at the indirect data start
    self.isa = bytes(isa)
    self.code: Buffer | None = None
    kinfo = next(k for k in _yaml(body(sec[".ze_info"]).decode())["kernels"] if k["name"] == name)
    env = kinfo["execution_env"]
    self.name, self.simd, self.skip = name, int(env["simd_size"]), int(env.get("offset_to_skip_per_thread_data_load", 0))
    self.inline_size = int(env.get("inline_data_payload_size", 0))
    if self.inline_size > 32: raise ValueError(f"{name}: inline_data_payload_size {self.inline_size} > 32")
    self.payload: list[dict[str, Any]] = kinfo.get("payload_arguments", [])
    self.ct_size = max((a["offset"] + a["size"] for a in self.payload), default=0)
    for field in ("has_stack_calls", "private_size", "spill_size", "slm_size", "barrier_count"):
      if env.get(field): raise NotImplementedError(f"{name}: execution_env.{field} = {env[field]} not supported yet")

  def cross_thread(self, groups:tuple[int, int, int], local:tuple[int, int, int], args:list[Any]) -> bytes:
    """Cross-thread data bytes for one dispatch: args[i] is an int (pointer VA or scalar) or bytes."""
    ct = bytearray(self.ct_size)
    u32s = lambda off, sz, vals: struct.pack_into(f"<{sz // 4}I", ct, off, *vals[: sz // 4])  # noqa: E731
    for a in self.payload:
      t, off, size = a["arg_type"], a["offset"], a["size"]
      if t == "global_id_offset": u32s(off, size, [0, 0, 0])
      elif t in ("local_size", "enqueued_local_size"): u32s(off, size, list(local))
      elif t == "num_work_groups": u32s(off, size, list(groups))
      elif t == "global_size": u32s(off, size, [g * l for g, l in zip(groups, local)])
      elif t == "work_dimensions": u32s(off, size, [3 if groups[2] * local[2] > 1 else 2 if groups[1] * local[1] > 1 else 1])
      elif t in ("arg_bypointer", "arg_byvalue"):
        v = args[a["arg_index"]]
        if t == "arg_bypointer" and a.get("addrmode") != "stateless": raise NotImplementedError(f"addrmode {a.get('addrmode')}")
        if isinstance(v, (bytes, bytearray)):
          if "source_offset" in a: v = v[a["source_offset"]:]
          ct[off : off + size] = bytes(v[:size]).ljust(size, b"\0")
        else:
          iv = int(v)
          if "source_offset" in a: iv = (iv >> (8 * a["source_offset"])) & ((1 << (8 * size)) - 1)
          else:
            if not (-(1 << (8 * size - 1)) <= iv < (1 << (8 * size))):
              raise OverflowError(f"{t} arg {a['arg_index']} value {iv:#x} does not fit {size} bytes")
            iv &= (1 << (8 * size)) - 1
          ct[off : off + size] = iv.to_bytes(size, "little")
      else: raise NotImplementedError(f"payload arg_type {t}")
    return bytes(ct)

  def batch(self, isa_va:int, groups:tuple[int, int, int], local:tuple[int, int, int], ct:bytes,
            ind_va:int, max_threads:int) -> tuple[list[int], bytes]:
    """Dwords of a self-contained batch: SBA, invalidate, CFE_STATE, COMPUTE_WALKER, flush, BB_END."""
    if not (all(x > 0 for x in groups) and all(x > 0 for x in local)): raise ValueError(f"groups {groups} and local {local} must be > 0")
    local_size = local[0] * local[1] * local[2]
    nthreads, exec_mask = -(-local_size // self.simd), (1 << ((local_size % self.simd) or self.simd)) - 1
    inline = ct[: self.inline_size].ljust(32, b"\0")
    ind_len = (len(ct) - self.inline_size + 63) & ~63 if len(ct) > self.inline_size else 0  # Xe2 indirect align = 64 B
    if ind_len and (ind_va & 63 or ind_va + ind_len > 1 << 32): raise ValueError(f"indirect VA {ind_va:#x} must be 64-aligned, < 4 GB")
    b = pack("PIPE_CONTROL", CommandStreamerStallEnable=1)
    b += pack("STATE_BASE_ADDRESS", GeneralStateBaseAddressModifyEnable=1, GeneralStateMOCS=8, GeneralStateBaseAddress=0,
              GeneralStateBufferSizeModifyEnable=1, GeneralStateBufferSize=0xFFFFF, StatelessDataPortAccessMOCS=8, L1CacheControl=2,
              IndirectObjectBaseAddressModifyEnable=1, IndirectObjectMOCS=8, IndirectObjectBaseAddress=0,
              IndirectObjectBufferSizeModifyEnable=1, IndirectObjectBufferSize=0xFFFFF,
              InstructionBaseAddressModifyEnable=1, InstructionMOCS=8, InstructionBaseAddress=isa_va,
              InstructionBuffersizeModifyEnable=1, InstructionBufferSize=0xFFFFF)
    b += pack("PIPE_CONTROL", CommandStreamerStallEnable=1, StateCacheInvalidationEnable=1, ConstantCacheInvalidationEnable=1,
              InstructionCacheInvalidateEnable=1, TextureCacheInvalidationEnable=1)
    b += pack("CFE_STATE", MaximumNumberofThreads=max_threads)
    simd = {16: 1, 32: 2}[self.simd]
    b += pack("COMPUTE_WALKER", body=dict(
      SIMDSize=simd, MessageSIMD=simd, GenerateLocalID=1, EmitLocal=7, EmitInlineParameter=int(self.inline_size > 0), ExecutionMask=exec_mask,
      LocalXMaximum=local[0] - 1, LocalYMaximum=local[1] - 1, LocalZMaximum=local[2] - 1,
      ThreadGroupIDXDimension=groups[0], ThreadGroupIDYDimension=groups[1], ThreadGroupIDZDimension=groups[2],
      IndirectDataLength=ind_len, IndirectDataStartAddress=ind_va if ind_len else 0,
      InterfaceDescriptor=dict(KernelStartPointer=self.skip, NumberofThreadsinGPGPUThreadGroup=nthreads),
      InlineData=list(struct.unpack("<8I", inline))))
    b += pack("PIPE_CONTROL", CommandStreamerStallEnable=1, UntypedDataPortCacheFlushEnable=1, HDCPipelineFlushEnable=1)
    b += pack("MI_BATCH_BUFFER_END")
    if len(b) & 1: b.append(0)
    return b, ct[self.inline_size :].ljust(ind_len, b"\0")
