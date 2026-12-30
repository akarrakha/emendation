import os, pathlib, struct, sys, unittest
from unicorn import UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_THUMB, UC_PROT_ALL, Uc
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
FIX_203 = pathlib.Path(os.environ.get("ZVM_FIXTURES_203", str(REPO_ROOT / "build/fixtures-203")))
FTP_LIBS_DIR = pathlib.Path(os.environ.get("ZVM_FTP_LIBS_DIR", str(FIX_203 / "ftp_libs")))
sys.path.insert(0, str(REPO_ROOT / "tests"))
import test_arm
test_arm.MINSS = FIX_203
test_arm.VIEWS = FIX_203
test_arm.FIXTURES = REPO_ROOT / "build/fixtures"
test_arm.VIEW6_FILE = test_arm.find_view6(test_arm.MINSS, test_arm.VIEWS, test_arm.FIXTURES)
test_arm.FIXTURE_VERSION = b"30110_06.2026060501\n"

IM_ELF = FIX_203 / "im.elf"
LIBDL_SO = FIX_203 / "libdl-2.11.2.so"
LIBOBJ_SO = FIX_203 / "libObj.so"

LIBDL_BASE = 0x42000000
LIBOBJ_BASE = 0x43000000
TAB3_PAGE1_NODE = 0x00dbd954
TAB3_PAGE1_ROWS = 0x00c2fdfc
VIEW_ON_TV_NODE = 0x010e9a90
FTP_FUNC_NODE = 0x010ec178
FTP_FUNC_PROPERTIES = 0x011fe860
IM_DLOPEN_GOT_VA = 0x000151dc
LIBDL_DLOPEN_VA = 0x00000bb0
OBJ_FTP_LAZY_INIT_VA = 0x0036817c


def map_elf_fixed(u, data, base_override=None):
    e_phoff = struct.unpack_from('<I', data, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from('<HH', data, 42)
    end_max = 0
    for i in range(e_phnum):
        p_type, p_off, p_va, _, p_fsz, p_msz, _, _ = struct.unpack_from('<IIIIIIII', data, e_phoff + i * e_phentsize)
        if p_type != 1:
            continue
        va = p_va if base_override is None else (base_override + p_va)
        start = va & ~0xfff
        end = (va + p_msz + 0xfff) & ~0xfff
        try:
            u.mem_map(start, end - start, UC_PROT_ALL)
        except Exception:
            pass
        u.mem_write(va, data[p_off:p_off + p_fsz])
        if end > end_max:
            end_max = end
    return end_max


class TestFtpPrototype(unittest.TestCase):
    def test_dlopen_redirect_and_libobj_lazy_init_and_net_menu(self):
        cfg = b'exposure=1\nawb_lock=1\nftp=1\n'
        arm = test_arm.Replay(config=cfg)
        u = arm.u

        # Map real im.elf (at its fixed ET_EXEC VA 0x8000..), real libdl-2.11.2.so, and real libObj.so text slice around 0x36817c
        map_elf_fixed(u, IM_ELF.read_bytes(), base_override=None)
        libdl_end = map_elf_fixed(u, LIBDL_SO.read_bytes(), base_override=LIBDL_BASE)

        # Map libObj.so code page containing 0x36817c (avoid mapping whole 21MB to keep test instant)
        obj_bytes = LIBOBJ_SO.read_bytes()
        obj_page_start = LIBOBJ_BASE + (OBJ_FTP_LAZY_INIT_VA & ~0xfff)
        u.mem_map(obj_page_start, 0x2000, UC_PROT_ALL)
        # In libObj.so PT_LOAD[0] starts at file off 0, va 0
        u.mem_write(obj_page_start, obj_bytes[OBJ_FTP_LAZY_INIT_VA & ~0xfff:(OBJ_FTP_LAZY_INIT_VA & ~0xfff) + 0x2000])
        obj_end = LIBOBJ_BASE + 0x013a0000

        # Map real A7C 2.03 libInfraFtpClient.so so ftp_dlopen_hook automatically hooks DmmInfo GOT!
        ftp_lib_path = FTP_LIBS_DIR / "libInfraFtpClient.so"
        ftp_base = 0x45000000
        ftp_end = map_elf_fixed(u, ftp_lib_path.read_bytes(), base_override=ftp_base)

        # Append libdl, libObj & libInfraFtpClient to /proc/self/maps
        extra_maps = (
            f"{LIBDL_BASE:08x}-{libdl_end:08x} r-xp 00000000 00:00 0 /lib/libdl-2.11.2.so\n"
            f"{LIBOBJ_BASE:08x}-{obj_end:08x} r-xp 00000000 00:00 0 /usr/lib/libObj.so\n"
            f"{ftp_base:08x}-{ftp_end:08x} r-xp 00000000 00:00 0 /setting/zvm/ftp/libInfraFtpClient.so\n"
        ).encode()
        arm.paths["/proc/self/maps"] = arm.paths["/proc/self/maps"] + extra_maps

        # 1. Run zvm_init()
        arm.call(arm.init)

        # Check im.elf dlopen GOT was patched to ftp_dlopen_hook!
        got_val = struct.unpack('<I', u.mem_read(IM_DLOPEN_GOT_VA, 4))[0]
        self.assertEqual(got_val, arm.symbols["ftp_dlopen_hook"], "im.elf dlopen GOT was not hooked")

        # 2. Test dlopen redirect by placing a tiny stub at LIBDL_BASE + LIBDL_DLOPEN_VA that records r0 string and returns 0x12345678
        # Save original bytes first (gate already passed in zvm_init), now replace with `movs r0, #42; bx lr` and hook code execution to capture path!
        captured_paths = []
        dlopen_addr = LIBDL_BASE + LIBDL_DLOPEN_VA
        def on_dlopen(uc, address, size, user_data):
            ptr = uc.reg_read(UC_ARM_REG_R0)
            s = bytes(uc.mem_read(ptr, 80)).split(b'\x00', 1)[0].decode('ascii', 'ignore')
            captured_paths.append(s)
            uc.reg_write(UC_ARM_REG_R0, 0xCAFE0000 + len(captured_paths))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        from unicorn import UC_HOOK_CODE
        h_dl = u.hook_add(UC_HOOK_CODE, on_dlopen, begin=dlopen_addr, end=dlopen_addr + 2)

        str_buf = 0x68000000
        u.mem_map(str_buf, 0x1000, UC_PROT_ALL)
        for i, test_s in enumerate([
            b'libInfraFtpClient.so\x00',
            b'/usr/lib/libInfraCertificate.so\x00',
            b'libOther.so\x00',
        ]):
            addr = str_buf + i * 64
            u.mem_write(addr, test_s)
            ret = arm.call(got_val, addr, 1)
            self.assertEqual(ret, 0xCAFE0001 + i)
        u.hook_del(h_dl)

        self.assertEqual(captured_paths, [
            '/setting/zvm/ftp/libInfraFtpClient.so',
            '/setting/zvm/ftp/libInfraCertificate.so',
            'libOther.so',
        ])

        # 3. Test libObj ObjFtpClient lazy-init hook!
        # Verify 0x36817c was patched with Thumb B.W (not stock 0x4ff0e92d)
        patched_word = struct.unpack('<I', u.mem_read(LIBOBJ_BASE + OBJ_FTP_LAZY_INIT_VA, 4))[0]
        self.assertNotEqual(patched_word, 0x4ff0e92d, "libObj 0x36817c was not hooked")

        # Build fake ObjFtpClient + infra_ftp + infra_cert with vtable[2]=Init stub, vtable[3]=Exit stub
        fake_mem = 0x69000000
        u.mem_map(fake_mem, 0x2000, UC_PROT_ALL)
        obj_self = fake_mem + 0x000
        infra_ftp = fake_mem + 0x100
        infra_cert = fake_mem + 0x200
        vt_ftp = fake_mem + 0x300
        vt_cert = fake_mem + 0x340
        stub_ftp_init = fake_mem + 0x400
        stub_cert_init = fake_mem + 0x420

        # Stubs: set [r0+0x2c]=1, [r0+0x28]=0x99, [r0+0x40]=0x88, return 0
        # Thumb: movs r1, #1; str r1, [r0, #0x2c]; str r1, [r0, #0x28]; str r1, [r0, #0x40]; movs r0, #0; bx lr
        stub_code = bytes.fromhex('0121 c162 8162 0164 0020 7047')
        u.mem_write(stub_ftp_init, stub_code)
        u.mem_write(stub_cert_init, stub_code)
        u.mem_write(vt_ftp + 8, struct.pack('<I', stub_ftp_init | 1))
        u.mem_write(vt_cert + 8, struct.pack('<I', stub_cert_init | 1))
        u.mem_write(infra_ftp, struct.pack('<I', vt_ftp))
        u.mem_write(infra_cert, struct.pack('<I', vt_cert))
        u.mem_write(obj_self + 0x4c, struct.pack('<I', infra_ftp))
        u.mem_write(obj_self + 0x54, struct.pack('<I', infra_cert))

        # Intercept execution when it jumps back into native 0x368180 (right after trampoline!)
        reached_native = []
        def on_native(uc, address, size, user_data):
            reached_native.append(address)
            # Return cleanly by popping {r4-r11, lr} that trampoline pushed!
            # Actually trampoline pushed {r4-r11, lr} (9 regs = 36 bytes), so pop lr and restore sp
            sp = uc.reg_read(UC_ARM_REG_SP)
            lr = struct.unpack('<I', uc.mem_read(sp + 32, 4))[0]
            uc.reg_write(UC_ARM_REG_SP, sp + 36)
            uc.reg_write(UC_ARM_REG_R0, 0x7777)
            uc.reg_write(UC_ARM_REG_PC, lr)

        h_nat = u.hook_add(UC_HOOK_CODE, on_native, begin=LIBOBJ_BASE + OBJ_FTP_LAZY_INIT_VA + 4, end=LIBOBJ_BASE + OBJ_FTP_LAZY_INIT_VA + 6)
        rc = arm.call((LIBOBJ_BASE + OBJ_FTP_LAZY_INIT_VA) | 1, obj_self)
        u.hook_del(h_nat)

        self.assertEqual(rc, 0x7777)
        self.assertEqual(len(reached_native), 1)
        self.assertEqual(struct.unpack('<I', u.mem_read(infra_ftp + 0x28, 4))[0], 1, "infra_ftp::Init not called")
        self.assertEqual(struct.unpack('<I', u.mem_read(infra_cert + 0x28, 4))[0], 1, "infra_cert::Init not called")

        # 4. Test ZV-E10 OEM A7C-order Network Tab 1/2 & 2/2 atomic rearrangement via late children_hook!
        test_arm.prepare_exposure_tree(arm, late=True)
        view = test_arm.VIEW
        caution = test_arm.CAUTION
        net_tab = 0x69000f00
        net_tab_arr = 0x69000f40
        net_page1 = view + 0x00db8b80
        net_page2 = view + 0x00daef5c
        net_rows1 = view + 0x00c2dbbc
        net_rows2 = view + 0x00c3092c
        sm_conn = caution + 0x010ebc50
        sm_send = caution + 0x010e809c
        pc_rem  = caution + 0x010eacd8
        air     = caution + 0x010ec4c0
        wifi    = caution + 0x010e82f4
        bt      = caution + 0x010e877c
        loc     = caution + 0x010e8a28
        bt_rmt  = caution + 0x010ea468
        dev_nm  = caution + 0x010ec538
        ipsec   = caution + 0x010eadc8
        rst     = caution + 0x010e8434
        ftp_node = caution + 0x010ec178
        ftp_child0 = 0x69001000
        ftp_children_arr = 0x69001100

        base_vt = caution + 0xfab968
        empty_props = 0x69001400
        u.mem_write(empty_props, struct.pack('<2I', 0, 0))
        for idx_n, n_addr in enumerate((sm_conn, sm_send, pc_rem, air, wifi, bt)):
            u.mem_write(n_addr, struct.pack('<10I', base_vt, 0, 0, empty_props, net_page1, 2, 0, idx_n + 1, idx_n + 1, 0))
        for idx_n, n_addr in enumerate((loc, bt_rmt, dev_nm, ipsec, rst)):
            u.mem_write(n_addr, struct.pack('<10I', base_vt, 0, 0, empty_props, net_page2, 2, 0, idx_n + 1, idx_n + 1, 0))
        u.mem_write(ftp_child0, struct.pack('<10I', base_vt, 0, 0, empty_props, 0, 0, 0, 0, 0, 0))
        u.mem_write(ftp_children_arr, struct.pack('<I', ftp_child0))
        u.mem_write(ftp_node, struct.pack('<10I', base_vt, ftp_children_arr, 1, caution + 0x011fe860, 0, 0, 0, 0, 0, 0))

        u.mem_write(net_rows1, struct.pack('<6I', sm_conn, sm_send, pc_rem, air, wifi, bt))
        u.mem_write(net_rows2, struct.pack('<5I', loc, bt_rmt, dev_nm, ipsec, rst))
        u.mem_write(net_page1, struct.pack('<10I', base_vt, net_rows1, 6, empty_props, net_tab, 1, 0, 1, 1, 0))
        u.mem_write(net_page2, struct.pack('<10I', base_vt, net_rows2, 5, empty_props, net_tab, 1, 0, 2, 2, 0))
        u.mem_write(net_tab_arr, struct.pack('<2I', net_page1, net_page2))
        u.mem_write(net_tab, struct.pack('<10I', base_vt, net_tab_arr, 2, empty_props, 0, 0, 0, 3, 3, 0))

        # Call children_hook on net_page1 (should atomically rearrange BOTH Page 1/2 and Page 2/2!)
        out_ch = 0x69001800
        out_cnt = 0x69001804
        try:
            arm.call(arm.symbols["children_hook"], net_page1, out_ch, out_cnt)
        except Exception:
            print(f"CRASH PC=0x{u.reg_read(UC_ARM_REG_PC):08x} LR=0x{u.reg_read(UC_ARM_REG_LR):08x} R0=0x{u.reg_read(UC_ARM_REG_R0):08x}")
            print("LOG:", arm.paths.get("/tmp/zvm_mod.log", b"").decode("ascii", "ignore"))
            raise

        p1_ptr = struct.unpack('<I', u.mem_read(net_page1 + 4, 4))[0]
        p1_cnt = struct.unpack('<I', u.mem_read(net_page1 + 8, 4))[0]
        p1_rows = struct.unpack('<6I', u.mem_read(p1_ptr, 24))
        p2_ptr = struct.unpack('<I', u.mem_read(net_page2 + 4, 4))[0]
        p2_cnt = struct.unpack('<I', u.mem_read(net_page2 + 8, 4))[0]
        p2_rows = struct.unpack('<6I', u.mem_read(p2_ptr, 24))
        bt_parent = struct.unpack('<I', u.mem_read(bt + 16, 4))[0]
        self.assertEqual(p1_cnt, 6)
        self.assertEqual(p1_rows, (sm_conn, sm_send, ftp_node, pc_rem, air, wifi))
        self.assertEqual(p2_cnt, 6)
        self.assertEqual(p2_rows, (bt, loc, bt_rmt, dev_nm, ipsec, rst))
        self.assertEqual(bt_parent, net_page2, "BluetoothSetting was not re-parented to Page 2/2")
        print("ALL 3 FTP CHAINS VERIFIED IN UNICORN ARM:")
        print("  1. im.elf dlopen GOT redirect:", captured_paths)
        print("  2. libObj 0x36817c lazy-init -> infra_ftp & infra_cert Init -> trampoline OK")
        print("  3. OEM A7C Network Tab 1/2 (FTP @ row 3) & 2/2 (BT @ row 1, 6 rows each) OK")

        # 5. Verify DmmInfo fallback GOT hook installed automatically by ftp_dlopen_hook!
        ctor_got = struct.unpack('<I', u.mem_read(ftp_base + 0x276e8, 4))[0]
        dtor_got = struct.unpack('<I', u.mem_read(ftp_base + 0x27b90, 4))[0]
        self.assertEqual(ctor_got, arm.symbols["ftp_dmm_ctor_hook"], "DmmInfo::C1 GOT not hooked")
        self.assertEqual(dtor_got, arm.symbols["ftp_dmm_dtor_hook"], "DmmInfo::D1 GOT not hooked")

        # Simulate native DmmInfo::C1 failing (is_valid stays 0) by intercepting ftp_base+0x1b44e and returning r0 immediately
        ctor_entry = ftp_base + 0x1b44e
        def on_native_dmm_fail(uc, address, size, user_data):
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        h_dmm = u.hook_add(UC_HOOK_CODE, on_native_dmm_fail, begin=ctor_entry, end=ctor_entry + 2)

        dmm_obj = 0x69001600
        u.mem_write(dmm_obj, b'\x00' * 0x60)
        arm.call(ctor_got, dmm_obj, 1, 0x100000, 0)
        u.hook_del(h_dmm)

        magic = struct.unpack('<I', u.mem_read(dmm_obj + 0x00, 4))[0]
        mem_sz = struct.unpack('<I', u.mem_read(dmm_obj + 0x28, 4))[0]
        w_addr = struct.unpack('<Q', u.mem_read(dmm_obj + 0x30, 8))[0]
        r_addr = struct.unpack('<Q', u.mem_read(dmm_obj + 0x40, 8))[0]
        is_valid = u.mem_read(dmm_obj + 0x58, 1)[0]
        self.assertEqual(magic, 0x5A564D46)
        self.assertEqual(mem_sz, 0x100000)
        self.assertNotEqual(w_addr, 0)
        self.assertEqual(w_addr, r_addr)
        self.assertEqual(is_valid, 1)

        # Call dtor_got and verify clean munmap & zeroing of magic/is_valid
        arm.call(dtor_got, dmm_obj)
        self.assertEqual(struct.unpack('<I', u.mem_read(dmm_obj + 0x00, 4))[0], 0)
        self.assertEqual(u.mem_read(dmm_obj + 0x58, 1)[0], 0)
        print(f"  4. DmmInfo fallback GOT hook: failed DMM -> mmap 0x{w_addr:08x} (1 MiB) -> munmap OK")

        # 5. Execute real CautionConfig.so FtpTransferFuncpage1/2/3::_getSubNode() through caution_bkup_read_hook!
        fake_bkup_fn = 0x69001a00
        # Thumb: movs r2, #0x58; strb r2, [r1, #0]; movs r0, #0; bx lr
        u.mem_write(fake_bkup_fn, bytes.fromhex('5822 0a70 0020 7047'))
        u.mem_write(caution + 0x1035a54, struct.pack('<I', fake_bkup_fn | 1))
        arm.call(arm.symbols["prepare_caution_bkup_got"])
        hooked_got = struct.unpack('<I', u.mem_read(caution + 0x1035a54, 4))[0]
        self.assertEqual(hooked_got, arm.symbols["caution_bkup_read_hook"], "CAUTION_BKUP_READ_GOT not hooked")

        got_base = caution + 0x01033818
        for off, target in [
            (0x582c0, caution + 0x010e4d04), (0x34288, caution + 0x010e2864),
            (0x40bec, caution + 0x010e2a78), (0x14b20, caution + 0x010e238c),
            (0x50844, caution + 0x010e4218), (0x1c128, caution + 0x010e3eec),
        ]:
            u.mem_write(got_base + off, struct.pack('<I', target))

        for idx_p, (fn_va, exp_arr, exp_cnt) in enumerate([
            (0x00d7634c, caution + 0x010e4d04, 2),
            (0x00d76440, caution + 0x010e2a78, 3),
            (0x00d7651c, caution + 0x010e4218, 3),
        ]):
            node_buf = 0x69001b00 + idx_p * 0x40
            u.mem_write(node_buf, b'\x00' * 0x30)
            arm.call((caution + fn_va) | 1, node_buf)
            got_arr, got_cnt = struct.unpack('<2I', u.mem_read(node_buf + 4, 8))
            self.assertEqual(got_arr, exp_arr, f"FTP page{idx_p+1} picked wrong array 0x{got_arr:08x}")
            self.assertEqual(got_cnt, exp_cnt, f"FTP page{idx_p+1} picked wrong count {got_cnt}")
        print("  5. Real CautionConfig FtpTransferFuncpage1/2/3::_getSubNode -> 0x56 Type01 (2+3+3 items) OK")


if __name__ == '__main__':
    unittest.main(verbosity=2)
