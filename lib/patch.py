#!/usr/bin/env python3
"""
VMmanager 6 license patch.

Patches the platform binary /opt/ispsystem/vm/bin/vm so that:
  * the RSA signature check of the license packet is bypassed;
  * licence expiration checks are disabled;
  * CPU-core / node / KVM / LXD limits are reported as ~1M and never asserted.

Named patch sites are resolved through the ELF symbol table (the binary is not
stripped), so the tool follows a rebuilt binary instead of fixed offsets.
The two anonymous helpers are found by byte signature. If a site cannot be
resolved unambiguously, nothing is written and the tool exits non-zero.

Usage:
    patch.py --bin /path/to/vm [--apply|--verify|--restore] [--json]
"""

import argparse
import json
import os
import shutil
import struct
import sys

BACKUP_SUFFIX = ".vmm6-unlimited.orig"

BIG = (1_048_576).to_bytes(4, "little")          # 0x00100000
MOV_EAX_BIG_RET = b"\xb8" + BIG + b"\xc3"        # mov eax, 0x100000 ; ret
SET_AL_RET = b"\xb0\x01\xc3"                     # mov al, 1 ; ret
RET = b"\xc3"
NOP6 = b"\x90" * 6

# name, symbol (mangled) or "", note, expected original prefix (hex), replacement (hex)
PATCHES = [
    (
        "signature_gate",
        "",
        "не прерывать разбор, если RSA-подпись не сошлась",
        "0f8411020000488b7b084885ff0f84e0020000488b2b",
        NOP6.hex(),
    ),
    (
        "rsa_verify",
        "",
        "всегда успешная «проверка» подписи пакета",
        "4156534881ec8800000089fb",
        MOV_EAX_BIG_RET.hex(),
    ),
    (
        "cpu_limit_enabled",
        "_ZNK2vm7license7License15CPULimitEnabledEv",
        "флаг «лимит по ядрам задан» = true",
        "0fb6475cc3",
        SET_AL_RET.hex(),
    ),
    (
        "cpu_limit_value",
        "_ZNK2vm7license7License15GetCPUCoreLimitEv",
        "значение лимита по ядрам",
        "31c0807f5c0074038b4758c3",
        MOV_EAX_BIG_RET.hex(),
    ),
    (
        "node_limit_enabled",
        "_ZNK2vm7license7License16NodeLimitEnabledEv",
        "флаг «лимит по узлам задан» = true",
        "0fb6472cc3",
        SET_AL_RET.hex(),
    ),
    (
        "node_limit_value",
        "_ZNK2vm7license7License12GetNodeLimitEv",
        "значение лимита по узлам",
        "31c0807f2c0074038b4728c3",
        MOV_EAX_BIG_RET.hex(),
    ),
    (
        "kvm_limit_enabled",
        "_ZNK2vm7license7License19KvmHostLimitEnabledEv",
        "флаг «лимит KVM-хостов задан» = true",
        "0fb6473cc3",
        SET_AL_RET.hex(),
    ),
    (
        "kvm_limit_value",
        "_ZNK2vm7license7License15GetKvmHostLimitEv",
        "значение лимита KVM-хостов",
        "31c0807f3c0074038b4738c3",
        MOV_EAX_BIG_RET.hex(),
    ),
    (
        "lxd_limit_enabled",
        "_ZNK2vm7license7License19LxdHostLimitEnabledEv",
        "флаг «лимит LXD-контейнеров задан» = true",
        "0fb6474cc3",
        SET_AL_RET.hex(),
    ),
    (
        "lxd_limit_value",
        "_ZNK2vm7license7License15GetLxdHostLimitEv",
        "значение лимита LXD-контейнеров",
        "31c0807f4c0074038b4748c3",
        MOV_EAX_BIG_RET.hex(),
    ),
    (
        "assert_expiration",
        "_ZNK2vm7license7License20AssertExpirationDateEv",
        "не проверять срок действия лицензии",
        "4156534883ec38807f7000",
        RET.hex(),
    ),
    (
        "assert_file_expiration",
        "_ZNK2vm7license7License24AssertFileExpirationDateEv",
        "не проверять срок файла лицензии",
        "41565350e8a74f000084c0",
        RET.hex(),
    ),
    (
        "assert_cpu_limit",
        "_ZNK2vm7license7License18AssertCPUCoreLimitEv",
        "не выбрасывать ошибку при превышении ядер",
        "554156534883ec30807f5c00",
        RET.hex(),
    ),
    (
        "assert_node_limit",
        "_ZNK2vm7license7License15AssertNodeLimitEv",
        "не выбрасывать ошибку при превышении узлов",
        "554156534883ec30807f2c00",
        RET.hex(),
    ),
    (
        "assert_host_limit",
        "_ZNK2vm7license7License15AssertHostLimitERKN5table11enumeration18VirtualizationTypeE",
        "не выбрасывать ошибку по лимиту хостов",
        "554156534883ec408b06",
        RET.hex(),
    ),
    (
        "assert_user_limit",
        "_ZNK2vm7license7License15AssertUserLimitEv",
        "не выбрасывать ошибку по лимиту пользователей",
        "554156534883ec3083bf0001000002750a",
        RET.hex(),
    ),
    (
        "assert_ip_limit",
        "_ZNK2vm7license7License13AssertIpLimitEi",
        "не выбрасывать ошибку по лимиту IP",
        "554156534883ec3083bf0001000002750e",
        RET.hex(),
    ),
    (
        "is_license_expired",
        "_ZNK2vm7license7License16IsLicenseExpiredEv",
        "IsLicenseExpired() -> false",
        "5541574156534883ec68",
        "31c0c3",
    ),
]


def load(path):
    with open(path, "rb") as f:
        return f.read()


def find_all(data, needle):
    hits, start = [], 0
    while True:
        i = data.find(needle, start)
        if i < 0:
            return hits
        hits.append(i)
        start = i + 1


def vaddr_to_off(data, va):
    """Map a virtual address to a file offset using the program headers."""
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phentsize = struct.unpack_from("<H", data, 0x36)[0]
    e_phnum = struct.unpack_from("<H", data, 0x38)[0]
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz = struct.unpack_from("<IIQQQQ", data, off)
        if p_type == 1 and p_vaddr <= va < p_vaddr + p_filesz:
            return p_offset + (va - p_vaddr)
    return None


def symbols(data):
    """Return {name: virtual address} from .symtab."""
    e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
    e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sections.append(struct.unpack_from("<IIQQQQIIQQ", data, off))
    out = {}
    for sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, _, _, sh_entsize in sections:
        if sh_type != 2:                        # SHT_SYMTAB
            continue
        strtab = sections[sh_link] if sh_link < len(sections) else None
        if not strtab:
            continue
        str_off = strtab[4]
        for i in range(sh_size // 24):
            name_off, info, other, shndx, value, size = struct.unpack_from("<IBBHQQ", data, sh_offset + i * 24)
            if not value:
                continue
            end = data.index(b"\0", str_off + name_off)
            out[data[str_off + name_off:end].decode("latin-1")] = value
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true")
    g.add_argument("--verify", action="store_true")
    g.add_argument("--restore", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    path = a.bin
    if not os.path.isfile(path):
        sys.exit("binary not found: %s" % path)

    if a.restore:
        bak = path + BACKUP_SUFFIX
        if not os.path.isfile(bak):
            sys.exit("backup not found: %s" % bak)
        shutil.copy2(bak, path)
        print("restored %s" % path)
        return

    data = load(path)
    if data[:4] != b"\x7fELF" or len(data) < 64:
        sys.exit("not an ELF binary: %s" % path)

    syms = symbols(data)
    out = bytearray(data)
    report, ok = [], True

    for name, sym, note, sig_hex, new_hex in PATCHES:
        sig = bytes.fromhex(sig_hex)
        new = bytes.fromhex(new_hex)
        pos = None
        state = "missing"

        if sym:
            va = syms.get(sym)
            if va is None:
                state = "no-symbol"
            else:
                pos = vaddr_to_off(data, va)
                if pos is None:
                    pos, state = None, "unmapped"
                elif data[pos:pos + len(new)] == new:
                    state = "already"
                elif data[pos:pos + len(sig)] == sig:
                    state = "patched"
                    out[pos:pos + len(new)] = new
                else:
                    state = "bytes-mismatch"
        else:
            done = find_all(data, new + sig[len(new):])
            todo = find_all(data, sig)
            if len(done) == 1:
                pos, state = done[0], "already"
            elif len(todo) == 1:
                pos, state = todo[0], "patched"
                out[pos:pos + len(new)] = new
            elif len(todo) > 1:
                state = "ambiguous(%d)" % len(todo)
            else:
                state = "missing"

        if state not in ("patched", "already"):
            ok = False
        report.append({"name": name, "note": note, "state": state,
                       "offset": hex(pos) if pos is not None else None})

    if a.apply and ok and bytes(out) != data:
        bak = path + BACKUP_SUFFIX
        if not os.path.isfile(bak):
            shutil.copy2(path, bak)
        with open(path, "wb") as f:
            f.write(bytes(out))

    if a.json:
        print(json.dumps({"ok": ok, "applied": a.apply, "sites": report}, ensure_ascii=False, indent=1))
    else:
        for r in report:
            print("[%-13s] %-22s %s" % (r["state"], r["name"], r["note"]))
        print("\nresult:", "OK" if ok else "MISMATCH")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
