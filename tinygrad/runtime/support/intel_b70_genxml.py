# Subset of Mesa Xe2 genxml for Intel Arc B70 compute batches.
# Field tuple: (name, lo, hi[, type="uint"[, default=None[, group_index=None]]]).
from typing import Any

FieldDef = tuple[str, int, int] | tuple[str, int, int, str] | tuple[str, int, int, str, str | None] | tuple[str, int, int, str, str | None, int]
DEFS: dict[str, tuple[int, list[FieldDef]]] = {
  "MI_BATCH_BUFFER_END": (1, [("EndContext", 0, 0, "bool"), ("MICommandOpcode", 23, 28, "uint", "10"), ("CommandType", 29, 31, "uint", "0")]),
  "COMPUTE_WALKER": (40, [
    ("DWordLength", 0, 7, "uint", "38"), ("PredicateEnable", 8, 8, "bool"), ("WorkloadPartitionEnable", 9, 9, "bool"),
    ("IndirectParameterEnable", 10, 10, "bool"), ("SystolicModeEnable", 14, 14, "bool"), ("CFESubOpcodeVariant", 15, 17, "uint", "0"),
    ("CFESubOpcode", 18, 23, "uint", "2"), ("ComputeCommandOpcode", 24, 26, "uint", "2"), ("Pipeline", 27, 28, "uint", "2"),
    ("CommandType", 29, 31, "uint", "3"), ("body", 32, 1280, "COMPUTE_WALKER_BODY")]),
  "COMPUTE_WALKER_BODY": (39, [
    ("IndirectDataLength", 32, 48), ("L3prefetchdisable", 49, 49, "bool"), ("PartitionDispatchParameter", 50, 61), ("PartitionType", 62, 63),
    ("IndirectDataStartAddress", 70, 95, "offset"), ("ComputeDispatchAllwalkerEnable", 96, 96), ("DispatchWalkOrder", 101, 102),
    ("MessageSIMD", 113, 114), ("TileLayout", 115, 117), ("WalkOrder", 118, 120), ("EmitInlineParameter", 121, 121, "bool"),
    ("EmitLocal", 122, 124), ("GenerateLocalID", 125, 125, "bool"), ("SIMDSize", 126, 127), ("ExecutionMask", 128, 159),
    ("LocalXMaximum", 160, 169), ("LocalYMaximum", 170, 179), ("LocalZMaximum", 180, 189), ("ThreadGroupIDXDimension", 192, 223),
    ("ThreadGroupIDYDimension", 224, 255), ("ThreadGroupIDZDimension", 256, 287), ("ThreadGroupIDStartingX", 288, 319),
    ("ThreadGroupIDStartingY", 320, 351), ("ThreadGroupIDStartingZ", 352, 383), ("PartitionID", 384, 415), ("PartitionSize", 416, 447),
    ("PreemptX", 448, 479), ("PreemptY", 480, 511), ("PreemptZ", 512, 543), ("WalkerID", 544, 547), ("OverdispatchTGcount", 552, 567),
    ("InterfaceDescriptor", 576, 831, "INTERFACE_DESCRIPTOR_DATA"), ("PostSync", 832, 991, "POSTSYNC_DATA"),
    *[("InlineData", 992 + 32 * i, 1023 + 32 * i, "uint", None, i) for i in range(8)]]),
  "POSTSYNC_DATA": (5, [
    ("Operation", 0, 1, "uint", "0"), ("HDCPipelineFlush", 2, 2, "bool"), ("MOCS", 4, 10), ("SystemMemoryFenceRequest", 11, 11, "bool"),
    ("DataportSubsliceCacheFlush", 12, 12, "bool"), ("DestinationAddress", 32, 95, "address"), ("ImmediateData", 96, 159)]),
  "INTERFACE_DESCRIPTOR_DATA": (8, [
    ("KernelStartPointer", 6, 31, "offset"), ("SoftwareExceptionEnable", 71, 71, "bool"), ("IllegalOpcodeExceptionEnable", 77, 77, "bool"),
    ("FloatingPointMode", 80, 80), ("SingleProgramFlow", 82, 82, "bool"), ("DenormMode", 83, 83), ("ThreadPreemption", 84, 84, "bool"),
    ("SamplerCount", 98, 100), ("SamplerStatePointer", 101, 127, "offset"), ("BindingTableEntryCount", 128, 132),
    ("BindingTablePointer", 133, 148, "offset"), ("NumberofThreadsinGPGPUThreadGroup", 160, 169),
    ("Threadgroupforwardprogressguarantee", 173, 173, "bool"), ("SharedLocalMemorySize", 176, 180), ("RoundingMode", 182, 183),
    ("ThreadGroupDispatchSize", 186, 187), ("NumberOfBarriers", 188, 190), ("BTDMode", 191, 191), ("PreferredSLMAllocationSize", 224, 227)]),
  "CFE_STATE": (6, [
    ("DWordLength", 0, 7, "uint", "4"), ("CFESubOpcodeVariant", 16, 17, "uint", "0"), ("CFESubOpcode", 18, 23, "uint", "0"),
    ("ComputeCommandOpcode", 24, 26, "uint", "2"), ("Pipeline", 27, 28, "uint", "2"), ("CommandType", 29, 31, "uint", "3"),
    ("ScratchSpaceBuffer", 42, 63), ("StackIDControl", 96, 97), ("ComputeDispatchAllwalkerEnable", 108, 108, "bool"),
    ("SingleSliceDispatchCCSMode", 109, 109, "bool"), ("OverDispatchControl", 110, 111), ("MaximumNumberofThreads", 112, 127)]),
  "STATE_BASE_ADDRESS": (22, [
    ("DWordLength", 0, 7, "uint", "20"), ("3DCommandSubOpcode", 16, 23, "uint", "1"), ("3DCommandOpcode", 24, 26, "uint", "1"),
    ("CommandSubType", 27, 28, "uint", "0"), ("CommandType", 29, 31, "uint", "3"), ("GeneralStateBaseAddressModifyEnable", 32, 32, "bool"),
    ("GeneralStateMOCS", 36, 42), ("GeneralStateBaseAddress", 44, 95, "address"), ("StatelessDataPortAccessMOCS", 112, 118),
    ("L1CacheControl", 119, 121), ("SurfaceStateBaseAddressModifyEnable", 128, 128, "bool"), ("SurfaceStateMOCS", 132, 138),
    ("SurfaceStateBaseAddress", 140, 191, "address"), ("DynamicStateBaseAddressModifyEnable", 192, 192, "bool"), ("DynamicStateMOCS", 196, 202),
    ("DynamicStateBaseAddress", 204, 255, "address"), ("IndirectObjectBaseAddressModifyEnable", 256, 256, "bool"), ("IndirectObjectMOCS", 260, 266),
    ("IndirectObjectBaseAddress", 268, 319, "address"), ("InstructionBaseAddressModifyEnable", 320, 320, "bool"), ("InstructionMOCS", 324, 330),
    ("InstructionBaseAddress", 332, 383, "address"), ("GeneralStateBufferSizeModifyEnable", 384, 384, "bool"), ("GeneralStateBufferSize", 396, 415),
    ("DynamicStateBufferSizeModifyEnable", 416, 416, "bool"), ("DynamicStateBufferSize", 428, 447),
    ("IndirectObjectBufferSizeModifyEnable", 448, 448, "bool"), ("IndirectObjectBufferSize", 460, 479),
    ("InstructionBuffersizeModifyEnable", 480, 480, "bool"), ("InstructionBufferSize", 492, 511),
    ("BindlessSurfaceStateBaseAddressModifyEnable", 512, 512, "bool"), ("BindlessSurfaceStateMOCS", 516, 522),
    ("BindlessSurfaceStateBaseAddress", 524, 575, "address"), ("BindlessSurfaceStateSize", 576, 607),
    ("BindlessSamplerStateBaseAddressModifyEnable", 608, 608, "bool"), ("BindlessSamplerStateMOCS", 612, 618),
    ("BindlessSamplerStateBaseAddress", 620, 671, "address"), ("BindlessSamplerStateBufferSize", 684, 703)]),
  "PIPE_CONTROL": (6, [
    ("DWordLength", 0, 7, "uint", "4"), ("HDCPipelineFlushEnable", 9, 9, "bool"), ("L3ReadOnlyCacheInvalidationEnable", 10, 10, "bool"),
    ("UntypedDataPortCacheFlushEnable", 11, 11, "bool"), ("CCSFlushEnable", 13, 13, "bool"), ("3DCommandSubOpcode", 16, 23, "uint", "0"),
    ("3DCommandOpcode", 24, 26, "uint", "2"), ("CommandSubType", 27, 28, "uint", "3"), ("CommandType", 29, 31, "uint", "3"),
    ("DepthCacheFlushEnable", 32, 32, "bool"), ("StallAtPixelScoreboard", 33, 33, "bool"), ("StateCacheInvalidationEnable", 34, 34, "bool"),
    ("ConstantCacheInvalidationEnable", 35, 35, "bool"), ("VFCacheInvalidationEnable", 36, 36, "bool"), ("ForceDeviceCoherency", 37, 37, "bool"),
    ("PipeControlFlushEnable", 39, 39, "bool"), ("NotifyEnable", 40, 40, "bool"), ("IndirectStatePointersDisable", 41, 41, "bool"),
    ("TextureCacheInvalidationEnable", 42, 42, "bool"), ("InstructionCacheInvalidateEnable", 43, 43, "bool"),
    ("RenderTargetCacheFlushEnable", 44, 44, "bool"), ("DepthStallEnable", 45, 45, "bool"), ("PostSyncOperation", 46, 47),
    ("PSSStallSyncEnable", 49, 49, "bool"), ("TLBInvalidate", 50, 50, "bool"), ("DepthStallSyncEnable", 51, 51, "bool"),
    ("CommandStreamerStallEnable", 52, 52, "bool"), ("StoreDataIndex", 53, 53), ("ProtectedMemoryEnable", 54, 54, "bool"),
    ("LRIPostSyncOperation", 55, 55), ("DestinationAddressType", 56, 56), ("FlushLLC", 58, 58, "bool"),
    ("ProtectedMemoryDisable", 59, 59, "bool"), ("CommandCacheInvalidateEnable", 61, 61, "bool"),
    ("Address", 66, 111, "address"), ("ImmediateData", 128, 191)]),
}


def _put(dw:list[int], lo:int, hi:int, v:int, signed:bool=False) -> None:
  w = hi - lo + 1
  if signed:
    if not (-(1 << (w - 1)) <= v < (1 << (w - 1))): raise ValueError(f"signed value {v:#x} does not fit bits {hi}:{lo}")
    v &= (1 << w) - 1
  elif v < 0 or v >> w: raise ValueError(f"value {v:#x} does not fit bits {hi}:{lo}")
  for b in range(lo // 32, hi // 32 + 1): dw[b] |= ((v << lo) >> (32 * b)) & 0xFFFFFFFF


def _pack_into(dw:list[int], name:str, base:int, values:dict[str, Any]) -> None:
  used: set[str] = set()
  for f in DEFS[name][1]:
    k, lo, hi = f[0], f[1] + base, f[2] + base
    t = f[3] if len(f) >= 4 else "uint"
    default = f[4] if len(f) >= 5 else None
    gi = f[5] if len(f) == 6 else None
    v: Any
    if gi is not None:
      if k not in values: continue
      v = values[k][gi] if gi < len(values[k]) else 0
    elif k in values: v = values[k]
    elif default is not None: v = int(default, 0)
    else: continue
    used.add(k)
    if t in DEFS:
      _pack_into(dw, t, lo, v)
      continue
    if t in ("offset", "address"):
      sh = lo % 32
      if v & ((1 << sh) - 1): raise ValueError(f"{name}.{k}: {v:#x} not {1 << sh}-byte aligned")
      v >>= sh
    elif t not in ("uint", "int", "bool", "mbo", "mbz"): raise TypeError(f"{name}.{k}: unsupported type {t}")
    _put(dw, lo, hi, int(v), signed=(t == "int"))
  if (extra := set(values) - used): raise KeyError(f"{name}: unknown fields {sorted(extra)}")


def pack(name:str, **values:Any) -> list[int]:
  dw = [0] * DEFS[name][0]
  _pack_into(dw, name, 0, values)
  return dw
