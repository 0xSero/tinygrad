# WIP: PCIe link and BAR bringup for Intel Arc Pro B70 behind Chestnut ASM2464 USB.
import time
from typing import Any
from tinygrad.runtime.support.usb import USB3, CustomASM24Controller

def open_usb3(retries:int=8) -> USB3:
  devs = USB3.list_devices(0x3801, 0x0001) + USB3.list_devices(0xADD1, 0x0001)
  if not devs: raise RuntimeError("Chestnut USB device not found")
  last: RuntimeError | None = None
  for _ in range(retries):
    try: return USB3(devs[0][0])
    except RuntimeError as e:
      last = e
      time.sleep(0.25)
  raise last or RuntimeError("failed to open USB3 device")

def open_ctrl() -> CustomASM24Controller:
  c = CustomASM24Controller.__new__(CustomASM24Controller)
  c.usb = open_usb3()
  return c

def _asm_io(u:CustomASM24Controller):
  return (lambda a: u.usb.control_read(0xE4, 1, value=a)[0],
          lambda a, v: u.usb.control_write(0xE5, value=a, index=v),
          lambda: u.usb.control_read(0xE4, 1, value=0x4092, index=0x0100)[0])

def link_up(u:CustomASM24Controller, gen:int=3, lanes_mask:int=0x00) -> int:
  rd, wr, phy = _asm_io(u)
  LTSSM, PERST, B403, B431, B430, HDDPC = 0xB450, 0xB480, 0xB403, 0xB431, 0xB430, 0xC656
  CA81, CA06, E764, C659, B298 = 0xCA81, 0xCA06, 0xE764, 0xC659, 0xB298
  want_gen_width, p, g3 = gen | ((4 if lanes_mask == 0 else 2) << 4), phy(), 1 if gen == 3 else 0
  if rd(LTSSM) == 0x78 and p == want_gen_width and rd(B403) == g3 and rd(B431) == lanes_mask: return p
  for a, v in ((PERST, 1), (B430, 0), (E764, 0), (C659, rd(C659) & ~1), (HDDPC, rd(HDDPC) & ~0x20)): wr(a, v)
  time.sleep(1.0)
  for a, v in ((PERST, 1), (B403, g3), (B430, rd(B430) & ~1), (HDDPC, rd(HDDPC) | 0x20)): wr(a, v)
  time.sleep(0.2)
  for a, v in ((CA81, 0x0E), (CA06, 0x21), (B431, lanes_mask), (E764, 0x1C), (C659, rd(C659) | 1), (B298, rd(B298) | 0x10), (PERST, 0)): wr(a, v)
  for _ in range(500):
    if rd(LTSSM) == 0x78 and ((phy() >> 4) & 0xF) >= (want_gen_width >> 4): break
    time.sleep(0.02)
  else: raise RuntimeError(f"PCIe link did not train to target {want_gen_width:#04x} (LTSSM={rd(LTSSM):#x} PHY={phy():#04x})")
  time.sleep(0.4)
  return phy()

def enumerate_and_bars(u:CustomASM24Controller) -> dict[int, int]:
  def cfg(bus:int, dev:int, o:int, v:int|None=None, s:int=4, fn:int=0) -> Any:
    return u.pcie_cfg_req(o, bus=bus, dev=dev, fn=fn, value=v, size=s)

  for bus in range(3):
    if (hdr := (cfg(bus, 0, 0xC) >> 16) & 0xFF) != 1: raise RuntimeError(f"bus {bus} dev 0: expected bridge, header {hdr:#x}")
    cfg(bus, 0, 0x18, bus | ((bus + 1) << 8) | (8 << 16))
  for dev, sec in ((1, 4), (2, 5)): cfg(3, dev, 0x18, 3 | (sec << 8) | (sec << 16))
  PREF_BASE, PREF_END = 32 << 30, (96 << 30) - 1
  for bus, dev in ((0, 0), (1, 0), (2, 0), (3, 1)):
    for o, v, s in ((0x20, 0xFFF0, 2), (0x22, 0, 2), (0x24, ((PREF_BASE >> 16) & 0xFFF0) | 1, 2),
                    (0x26, ((PREF_END >> 16) & 0xFFF0) | 1, 2), (0x28, PREF_BASE >> 32, 4), (0x2C, PREF_END >> 32, 4), (4, 6, 2)):
      cfg(bus, dev, o, v, s)
  GPU, sizes = (4, 0), dict[int, int]()
  cfg(*GPU, 4, 0, 2)
  for bar in (0, 2):
    o = 0x10 + 4 * bar
    lo0, hi0 = cfg(*GPU, o), cfg(*GPU, o + 4)
    cfg(*GPU, o, 0xFFFFFFFF)
    cfg(*GPU, o + 4, 0xFFFFFFFF)
    sizes[bar] = (~((cfg(*GPU, o + 4) << 32) | (cfg(*GPU, o) & ~0xF)) + 1) & 0xFFFFFFFFFFFFFFFF
    cfg(*GPU, o, lo0)
    cfg(*GPU, o + 4, hi0)
  if sizes.get(2) != (32 << 30): raise RuntimeError(f"BAR2 size wrong: {sizes.get(2, 0) >> 20} MB")
  for bar, a in ((0, 32 << 30), (2, 64 << 30)):
    cfg(*GPU, 0x10 + 4 * bar, (a & 0xFFFFFFFF) | 0xC)
    cfg(*GPU, 0x14 + 4 * bar, a >> 32)
  cfg(*GPU, 4, 6, 2)
  return sizes

def bringup_b70() -> dict[str, Any]:
  u = open_ctrl()
  rd, wr, phy = _asm_io(u)

  def clear_sticky() -> None:
    for v in (0, 1, 3, 0): wr(0xB481, v)  # sticky MCU lane state blocks Gen3 x4 training
    wr(0xB298, rd(0xB298) & ~0x10)

  p = phy()
  if not (rd(0xB450) == 0x78 and p == 0x43 and rd(0xB403) == 1 and rd(0xB431) == 0):
    clear_sticky()
    try: p = link_up(u, gen=3, lanes_mask=0x00)
    except Exception:
      u.usb.control_write(0xF3, value=0, timeout=5000)
      wr(0xC62F, 0x02)
      time.sleep(2)
      wr(0xC62F, 0x03)
      time.sleep(0.5)
      u.usb.control_write(0xF3, value=1, timeout=5000)
      time.sleep(3)
      clear_sticky()
      try: p = link_up(u, gen=3, lanes_mask=0x00)
      except Exception: p = link_up(u, gen=3, lanes_mask=0x0C)
  sizes = enumerate_and_bars(u)
  if (gmd := int.from_bytes(bytes(u.pcie_mem_read((32 << 30) + 0xD8C, 4)), "little")) != 0x05008000:
    raise RuntimeError(f"unexpected B70 GMD_ID {gmd:#010x}")
  return {"phy": p, "gen": p & 0xF, "width": (p >> 4) & 0xF, "bar_sizes": sizes, "gmd": gmd}

if __name__ == "__main__": print(bringup_b70())
