import os, struct, tempfile, unittest
from pathlib import Path
from tinygrad.helpers import getenv
from tinygrad.runtime.support.intel_b70 import B70, BAR0, BAR2, CCS0, PAGE, Runtime, VM, VRAM_USABLE
from tinygrad.runtime.support.intel_b70_bringup import open_usb3
from tinygrad.runtime.support.intel_b70_genxml import pack
from tinygrad.runtime.support.intel_b70_zebin import Kernel, _yaml


def _make_elf(ze_info:str, isa:bytes=b"\x01\x00\x00\x00" * 4, name:str="k", rels:list[tuple[int, str]]|None=None, rela:bool=False) -> bytes:
  sections: list[tuple[str, int, int, bytes]] = [("", 0, 0, b""), (f".text.{name}", 1, 0, isa), (".ze_info", 1, 0, ze_info.encode())]
  if rels is not None:
    strtab, symtab = bytearray(b"\0"), bytearray(24)
    rel_bytes = bytearray()
    for sym_idx, (off, sym) in enumerate(rels, start=1):
      st_name = len(strtab)
      strtab += sym.encode() + b"\0"
      symtab += struct.pack("<IBBHQQ", st_name, 0, 0, 0, 0, 0)
      rel_bytes += struct.pack("<QQq" if rela else "<QQ", off, sym_idx << 32, *([0] if rela else []))
    sections += [(".symtab", 2, 24, bytes(symtab)), (".strtab", 3, 0, bytes(strtab)),
                 (f".rel{'a' if rela else ''}.text.{name}", 4 if rela else 9, 24 if rela else 16, bytes(rel_bytes))]
  shstrtab = bytearray()
  name_offs = []
  for sname, *_ in sections:
    name_offs.append(len(shstrtab))
    shstrtab += sname.encode() + b"\0"
  sections.append((".shstrtab", 3, 0, bytes(shstrtab)))
  name_offs.append(len(shstrtab) - len(b".shstrtab\0"))
  blob = bytearray(64)
  shdrs = bytearray()
  for noff, (_, stype, entsize, content) in zip(name_offs, sections):
    soff = len(blob)
    blob += content
    shdrs += struct.pack("<IIQQQQIIQQ", noff, stype, 0, 0, soff, len(content), 0, 0, 0, entsize)
  shoff = len(blob)
  blob += shdrs
  struct.pack_into("<16sHHIQQQIHHHHHH", blob, 0, b"\x7fELF\x02\x01\x01" + bytes(9), 1, 0, 1, 0, 0,
                   shoff, 0, 64, 0, 0, 64, len(sections), len(sections) - 1)
  return bytes(blob)


class _FakeCtrl:
  def __init__(self, regs:dict[int, int]|None=None, fence_auto:bool=False):
    self.regs, self.reads, self.writes, self.fence_auto = dict(regs or {}), [], [], fence_auto
    self.vram: dict[int, int] = {}
    self.ctx_ring_vram = self.ctx_fence_vram = 0

  def pcie_mem_read(self, addr:int, nbytes:int) -> bytes:
    self.reads.append((addr, nbytes))
    if BAR0 <= addr < BAR2:
      return b"".join(struct.pack("<I", self.regs.get(addr - BAR0 + i, 0)) for i in range(0, nbytes, 4))
    off = addr - BAR2
    return bytes(self.vram.get(off + i, 0) for i in range(nbytes))

  def pcie_mem_write(self, addr:int, data:bytes) -> None:
    self.writes.append((addr, len(data)))
    if BAR0 <= addr < BAR2:
      off = addr - BAR0
      for i in range(0, len(data), 4): self.regs[off + i] = struct.unpack_from("<I", data, i)[0]
      if self.fence_auto and off == CCS0 + 0x550:
        ring_vram = self.ctx_ring_vram
        seq = struct.unpack("<I", bytes(self.vram.get(ring_vram + 32 + i, 0) for i in range(4)))[0]
        for i, b in enumerate(struct.pack("<I", seq)): self.vram[self.ctx_fence_vram + i] = b
    else:
      off = addr - BAR2
      for i, b in enumerate(data): self.vram[off + i] = b


def _fake_b70(regs:dict[int, int]|None=None, fence_auto:bool=False) -> tuple[B70, _FakeCtrl]:
  dev = B70.__new__(B70)
  dev.u = ctrl = _FakeCtrl(regs, fence_auto=fence_auto)  # type: ignore[assignment]
  dev.vram_next, dev.ggtt_next, dev.ctx_id = 1 << 30, 16 << 20, 0
  return dev, ctrl


@unittest.skipUnless(getenv("B70_TEST"), "set B70_TEST=1 with Intel Arc B70 behind Chestnut ASM2464")
class TestIntelArcB70(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    cls.dev = B70()

  def test_topology_and_32gib_host_rw(self):
    dev = self.dev
    dev.gt_reset()
    dev.gt_init()
    topo = dev.topology()
    self.assertEqual((topo["dss"], topo["eus_per_dss"], topo["threads"]), (32, 8, 2048))
    for off in (0, VRAM_USABLE - PAGE):
      pat = os.urandom(4096)
      dev.vwrite(off, pat)
      self.assertEqual(bytes(dev.vread(off, 4096)), pat)

  @unittest.skipUnless(getenv("B70_KERNEL_DIR", ""), "set B70_KERNEL_DIR to zebin directory")
  def test_zebin_fill2_and_add3(self):
    rt, here, N = Runtime(self.dev), getenv("B70_KERNEL_DIR", ""), 4096
    fill2 = rt.load(f"{here}/fill2_bmg.bin", "fill2")
    add3 = rt.load(f"{here}/add3_bmg.bin", "add3")
    out, a = rt.alloc(4 * N), rt.alloc(4 * N)
    rt.write(a, struct.pack(f"<{N}I", *[3 * i for i in range(N)]))
    rt.launch(fill2, (N // 32, 1, 1), (32, 1, 1), [out.va])
    vals = struct.unpack(f"<{N}I", rt.read(out, 4 * N))
    self.assertEqual(vals, tuple(0xC0DE0000 + i for i in range(N)))
    for K, local in ((0x1000, 32), (0x77, 64), (0xABCDE, 128)):
      with self.subTest(K=K, local=local):
        rt.launch(add3, (N // local, 1, 1), (local, 1, 1), [out.va, a.va, K])
        vals = struct.unpack(f"<{N}I", rt.read(out, 4 * N))
        self.assertEqual(vals, tuple(4 * i + K for i in range(N)))


class TestIntelArcB70Offline(unittest.TestCase):
  def _load_kernel(self, ze_info:str, isa:bytes=b"\x11\x22\x33\x44\x55\x66\x77\x88", name:str="k",
                   rels:list[tuple[int, str]]|None=None, rela:bool=False) -> Kernel:
    with tempfile.TemporaryDirectory() as td:
      p = Path(td) / "k.bin"
      p.write_bytes(_make_elf(ze_info, isa, name, rels, rela))
      return Kernel(p, name)

  def test_genxml_pack_and_validation(self):
    self.assertEqual(pack("MI_BATCH_BUFFER_END"), [0x05000000])
    cfe = pack("CFE_STATE", MaximumNumberofThreads=2048)
    self.assertEqual((len(cfe), cfe[3] >> 16), (6, 2048))
    pc = pack("PIPE_CONTROL", CommandStreamerStallEnable=1, UntypedDataPortCacheFlushEnable=1, HDCPipelineFlushEnable=1)
    self.assertEqual((len(pc), (pc[0] >> 9) & 1, (pc[0] >> 11) & 1, (pc[1] >> 20) & 1), (6, 1, 1, 1))
    sba = pack("STATE_BASE_ADDRESS", InstructionBaseAddressModifyEnable=1, InstructionBaseAddress=0x10_0000_1000)
    self.assertEqual((len(sba), ((sba[11] << 32) | sba[10]) & ~0xFFF), (22, 0x10_0000_1000))
    inline = [0x100 + i for i in range(8)]
    cw = pack("COMPUTE_WALKER", body=dict(
      SIMDSize=2, MessageSIMD=2, ExecutionMask=0x7FFFF, IndirectDataLength=64, IndirectDataStartAddress=0x8000_0040,
      InterfaceDescriptor=dict(KernelStartPointer=0x80, NumberofThreadsinGPGPUThreadGroup=2, PreferredSLMAllocationSize=5),
      PostSync=dict(Operation=1, DestinationAddress=0x1000, ImmediateData=42), InlineData=inline,
    ))
    self.assertEqual((len(cw), cw[2] & 0x1FFFF, cw[3] & ~0x3F, cw[5], cw[19] & ~0x3F, cw[26] & 0xF), (40, 64, 0x8000_0040, 0x7FFFF, 0x80, 5))
    self.assertEqual(cw[32:40], inline)
    with self.assertRaises(ValueError): pack("COMPUTE_WALKER", body=dict(IndirectDataStartAddress=0x8000_0010))
    with self.assertRaises(ValueError): pack("STATE_BASE_ADDRESS", InstructionBaseAddress=0x1004)
    with self.assertRaises(KeyError): pack("MI_BATCH_BUFFER_END", NoSuchField=1)
    with self.assertRaises(ValueError): pack("CFE_STATE", MaximumNumberofThreads=-1)
    with self.assertRaises(ValueError): pack("CFE_STATE", MaximumNumberofThreads=1 << 16)

  def test_yaml_reader(self):
    self.assertEqual(_yaml(""), {})
    doc = _yaml("""---
# top comment
kernels:
  - name: "foo#bar" # inline comment
    tags: [alpha, 'beta', true, false, 0x10, -5]
    items:
      - one
      - two
    empty:
...
""")
    k = doc["kernels"][0]
    self.assertEqual(k["name"], "foo#bar")
    self.assertEqual(k["tags"], ["alpha", "beta", True, False, 16, -5])
    self.assertEqual(k["items"], ["one", "two"])
    self.assertIsNone(k["empty"])

  def test_zebin_reloc_and_guards(self):
    base_info = "kernels:\n  - name: k\n    execution_env:\n      simd_size: 32\n"
    k = self._load_kernel(base_info, isa=struct.pack("<II", 0xDEADBEEF, 0xCAFEBABE), rels=[(0, "__INTEL_PATCH_CROSS_THREAD_OFFSET_OFF_R0")])
    self.assertEqual(struct.unpack_from("<I", k.isa, 0)[0], 0)
    with self.assertRaises(NotImplementedError): self._load_kernel(base_info, rels=[(0, "UNKNOWN_SYM")])
    with self.assertRaises(NotImplementedError): self._load_kernel(base_info, rels=[(0, "X")], rela=True)
    with self.assertRaises(ValueError): self._load_kernel(base_info + "      inline_data_payload_size: 36\n")
    for bad in ("has_stack_calls", "private_size", "spill_size", "slm_size", "barrier_count"):
      with self.subTest(flag=bad), self.assertRaises(NotImplementedError): self._load_kernel(base_info + f"      {bad}: 1\n")

  def test_zebin_cross_thread_and_batch(self):
    ze_info = """kernels:
  - name: k
    execution_env:
      simd_size: 32
      inline_data_payload_size: 32
      offset_to_skip_per_thread_data_load: 64
    payload_arguments:
      - arg_type: global_id_offset
        offset: 0
        size: 12
      - arg_type: local_size
        offset: 12
        size: 12
      - arg_type: enqueued_local_size
        offset: 24
        size: 12
      - arg_type: num_work_groups
        offset: 36
        size: 12
      - arg_type: global_size
        offset: 48
        size: 12
      - arg_type: work_dimensions
        offset: 60
        size: 4
      - arg_type: arg_bypointer
        arg_index: 0
        addrmode: stateless
        offset: 64
        size: 8
      - arg_type: arg_byvalue
        arg_index: 1
        offset: 72
        size: 4
      - arg_type: arg_byvalue
        arg_index: 2
        offset: 76
        size: 4
        source_offset: 0
      - arg_type: arg_byvalue
        arg_index: 2
        offset: 80
        size: 4
        source_offset: 4
      - arg_type: arg_byvalue
        arg_index: 3
        offset: 84
        size: 4
        source_offset: 4
"""
    k = self._load_kernel(ze_info)
    ct = k.cross_thread((2, 3, 1), (4, 5, 1), [0x10_0000_2000, -12345, 0x11223344_55667788, struct.pack("<II", 0xAA, 0xBB)])
    self.assertEqual(struct.unpack_from("<3I", ct, 0), (0, 0, 0))
    self.assertEqual(struct.unpack_from("<3I", ct, 12), (4, 5, 1))
    self.assertEqual(struct.unpack_from("<3I", ct, 24), (4, 5, 1))
    self.assertEqual(struct.unpack_from("<3I", ct, 36), (2, 3, 1))
    self.assertEqual(struct.unpack_from("<3I", ct, 48), (8, 15, 1))
    self.assertEqual(struct.unpack_from("<I", ct, 60)[0], 2)
    self.assertEqual(struct.unpack_from("<Q", ct, 64)[0], 0x10_0000_2000)
    self.assertEqual(struct.unpack_from("<i", ct, 72)[0], -12345)
    self.assertEqual(struct.unpack_from("<II", ct, 76), (0x55667788, 0x11223344))
    self.assertEqual(struct.unpack_from("<I", ct, 84)[0], 0xBB)
    self.assertEqual(struct.unpack_from("<I", k.cross_thread((1, 1, 1), (1, 1, 1), [0, -1, 0, b""]), 60)[0], 1)
    self.assertEqual(struct.unpack_from("<I", k.cross_thread((1, 1, 2), (1, 1, 1), [0, 0, 0, b""]), 60)[0], 3)
    with self.assertRaises(OverflowError): k.cross_thread((1, 1, 1), (1, 1, 1), [0, 1 << 32, 0, b""])
    with self.assertRaises(NotImplementedError):
      self._load_kernel("kernels:\n  - name: k\n    execution_env:\n      simd_size: 32\n"
                        "    payload_arguments:\n      - arg_type: arg_bypointer\n        arg_index: 0\n"
                        "        addrmode: stateful\n        offset: 0\n        size: 8\n").cross_thread((1, 1, 1), (1, 1, 1), [0])
    # IndirectDataLength 64B alignment: 88 - 32 = 56 -> 64; 96 - 32 = 64; 100 - 32 = 68 -> 128
    # Batch layout: PIPE_CONTROL(6) + SBA(22) + PIPE_CONTROL(6) + CFE_STATE(6) + COMPUTE_WALKER(40)
    cw_off = 6 + 22 + 6 + 6
    batch, ind = k.batch(0x10_0000_0000, (1, 1, 1), (19, 1, 1), ct, 0x8000_0000, 2048)
    self.assertEqual((len(ind), batch[cw_off + 2] & 0x1FFFF, batch[cw_off + 5], (batch[cw_off + 4] >> 25) & 1), (64, 64, 0x7FFFF, 1))
    self.assertEqual(len(k.batch(0x10_0000_0000, (1, 1, 1), (32, 1, 1), bytes(96), 0x8000_0000, 2048)[1]), 64)
    self.assertEqual(len(k.batch(0x10_0000_0000, (1, 1, 1), (32, 1, 1), bytes(100), 0x8000_0000, 2048)[1]), 128)
    k0 = self._load_kernel("kernels:\n  - name: k\n    execution_env:\n      simd_size: 32\n      inline_data_payload_size: 0\n")
    self.assertEqual((k0.batch(0x10_0000_0000, (1, 1, 1), (1, 1, 1), b"", 0x8000_0000, 2048)[0][cw_off + 4] >> 25) & 1, 0)
    self.assertEqual(k0.batch(0x10_0000_0000, (1, 1, 1), (1, 1, 1), b"", 0x8000_0000, 2048)[0][cw_off + 5], 1)
    k16 = self._load_kernel("kernels:\n  - name: k\n    execution_env:\n      simd_size: 16\n")
    self.assertEqual(k16.batch(0x10_0000_0000, (1, 1, 1), (16, 1, 1), b"", 0x8000_0000, 2048)[0][cw_off + 5], 0xFFFF)
    self.assertEqual(k16.batch(0x10_0000_0000, (1, 1, 1), (7, 1, 1), b"", 0x8000_0000, 2048)[0][cw_off + 5], 0x7F)
    with self.assertRaises(ValueError): k0.batch(0x10_0000_0000, (0, 1, 1), (32, 1, 1), b"", 0x8000_0000, 2048)
    with self.assertRaises(ValueError): k0.batch(0x10_0000_0000, (1, 1, 1), (0, 1, 1), b"", 0x8000_0000, 2048)
    with self.assertRaises(ValueError): k.batch(0x10_0000_0000, (1, 1, 1), (32, 1, 1), ct, 0x8000_0020, 2048)
    with self.assertRaises(ValueError): k.batch(0x10_0000_0000, (1, 1, 1), (32, 1, 1), ct, 1 << 32, 2048)

  def test_fake_device_vm_and_runtime(self):
    dev, ctrl = _fake_b70({0x913C: 0xFFFFFFFF, 0x9134: 0xFF}, fence_auto=True)
    topo = dev.topology()
    self.assertEqual((topo["dss"], topo["eus_per_dss"], topo["threads"]), (32, 8, 2048))
    self.assertEqual(dev.vread(0, 0), b"")
    self.assertEqual(ctrl.reads, [(BAR0 + 0x913C, 4), (BAR0 + 0x9150, 4), (BAR0 + 0x9154, 4), (BAR0 + 0x9144, 4),
                                  (BAR0 + 0x9148, 4), (BAR0 + 0x914C, 4), (BAR0 + 0x9134, 4)])
    self.assertEqual(dev.valloc(PAGE, 0x10000), 1 << 30)
    with self.assertRaises(MemoryError): dev.valloc(VRAM_USABLE)
    vm = VM(dev)
    va, pa = 0x10_0000_0000, 1 << 30
    vm.map(va, pa, 2 * PAGE, sysmem=False)
    vm.map(va + 4 * PAGE, pa + 4 * PAGE, PAGE, sysmem=True)
    def walk(addr:int) -> int:
      cur = vm.root
      for lvl in (4, 3, 2, 1):
        idx = (addr >> (12 + 9 * lvl)) & 511
        cur = struct.unpack("<Q", dev.vread(cur + idx * 8, 8))[0] & ~0xFFF
      return struct.unpack("<Q", dev.vread(cur + ((addr >> 12) & 511) * 8, 8))[0]
    self.assertEqual(walk(va), pa | 1 | 2 | VM.UC | (1 << 11))
    self.assertEqual(walk(va + PAGE), (pa + PAGE) | 1 | 2 | VM.UC | (1 << 11))
    self.assertEqual(walk(va + 4 * PAGE), (pa + 4 * PAGE) | 1 | 2 | VM.UC)
    with self.assertRaises(ValueError): vm.map(va + 1, pa, PAGE)
    with self.assertRaises(ValueError): vm.map(va, pa + 1, PAGE)
    rt = Runtime(dev, reset=False)
    ctrl.ctx_ring_vram, ctrl.ctx_fence_vram = rt.ctx.vram, rt.ctx.fence
    k = self._load_kernel("kernels:\n  - name: k\n    execution_env:\n      simd_size: 32\n      inline_data_payload_size: 32\n"
                          "    payload_arguments:\n      - arg_type: arg_bypointer\n        arg_index: 0\n"
                          "        addrmode: stateless\n        offset: 32\n        size: 8\n")
    k.code = rt.alloc(64)
    rt.launch(k, (1, 1, 1), (32, 1, 1), [0x10_0000_2000])
    self.assertEqual(ctrl.regs[CCS0 + 0x550], 1)
    self.assertEqual(struct.unpack("<Q", rt.read(rt.ind, 8))[0], 0x10_0000_2000)
    k_big = self._load_kernel("kernels:\n  - name: k\n    execution_env:\n      simd_size: 32\n"
                              "    payload_arguments:\n      - arg_type: arg_byvalue\n        arg_index: 0\n        offset: 4096\n        size: 4\n")
    k_big.code = rt.alloc(64)
    with self.assertRaises(ValueError): rt.launch(k_big, (1, 1, 1), (32, 1, 1), [1])

  def test_open_usb3_zero_retries(self):
    from unittest.mock import patch
    with patch("tinygrad.runtime.support.intel_b70_bringup.USB3.list_devices", return_value=[(None, "fake")]):
      with self.assertRaises(RuntimeError): open_usb3(retries=0)


if __name__ == "__main__":
  unittest.main()
