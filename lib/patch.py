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

# name, symbol (mangled) or "", note, expected original prefix (hex), replacement (hex),
# optional tail prefix and its replacement (for two-part sites)
PATCHES = [
    (
        "assert_license",
        "_ZN2vm12subscription13AssertLicenseERKNSt3__110shared_ptrIN3isp2db8database5CacheEEE",
        "не требовать наличия лицензии вообще",
        "4156534881ec",
        RET.hex(),
    ),
    (
        "ctor_no_license",
        "_ZN2vm7license7LicenseC1ENSt3__110shared_ptrIN3isp2db8database5CacheEEE",
        "пустая лицензия: не уходить в ветку «нет лицензии»",
        "80bc2438010000000f84",
        "80bc243801000000b00190",
        True,
        None,
        None,
    ),
    (
        "ctor_bad_signature",
        "_ZN2vm7license7LicenseC1ENSt3__110shared_ptrIN3isp2db8database5CacheEEE",
        "неверная подпись: не уходить в ветку ошибки",
        "807c2470090f84",
        "807c247009b00190",
        "branch",
        None,
        None,
    ),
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
        "41565350e8",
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


def find_all_rel(data, needle):
    """find_all() for signatures that end with a rel32 jump displacement whose
    exact value moves whenever the code is rebuilt. The trailing 4 bytes are
    ignored, so the needle must carry them as trailing wildcards."""
    body = needle[:-4]
    out, start = [], 0
    while True:
        i = data.find(body, start)
        if i < 0:
            return out
        disp = data[i + len(body):i + len(body) + 4]
        if len(disp) == 4:
            out.append(i)
        start = i + 1


def find_all_prefix(data, needle):
    """find_all() for short prefixes whose following bytes shift between builds:
    the last byte of the needle is ignored."""
    return find_all(data, needle[:-1])


def find_all_variants(data, needle):
    """find_all() that tolerates one differing byte in the middle of the needle
    (stack offsets of a compare can move between builds)."""
    variants = [needle]
    for i in range(1, len(needle) - 1):
        for b in range(256):
            if b != needle[i]:
                variants.append(needle[:i] + bytes([b]) + needle[i + 1:])
    out = set()
    for v in variants:
        out.update(find_all(data, v))
    return sorted(out)


def find_all_branch(data, needle):
    """find_all() for a `cmp` followed by a conditional branch. Both the compared
    stack slot and the branch target shift between builds, so only the opcode
    prefix and the branch opcode are matched."""
    head, branch = needle[:3], needle[4]
    out, start = [], 0
    while True:
        i = data.find(head, start)
        if i < 0:
            return out
        if i + 5 <= len(data) and data[i + 4] == branch:
            out.append(i)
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


def elf_sections(data):
    """Return the raw section-header table as a list of tuples."""
    e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
    e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    out = []
    for i in range(e_shnum):
        out.append(struct.unpack_from("<IIQQQQIIQQ", data, e_shoff + i * e_shentsize))
    return out


def symbol_range(data, va):
    """Size of the symbol starting at `va` (0 if it cannot be determined)."""
    e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
    e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    for i in range(e_shnum):
        sh_name, sh_type, _, _, sh_offset, sh_size, sh_link, _, _, _ = \
            struct.unpack_from("<IIQQQQIIQQ", data, e_shoff + i * e_shentsize)
        if sh_type != 2:
            continue
        for j in range(sh_size // 24):
            _, _, _, _, value, size = struct.unpack_from("<IBBHQQ", data, sh_offset + j * 24)
            if value == va:
                return size
    return 0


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

    for name, sym, note, sig_hex, new_hex, *tail in PATCHES:
        sig = bytes.fromhex(sig_hex)
        new = bytes.fromhex(new_hex)
        tail = list(tail) + [None, None, None]
        mode = tail[0]
        tail = tail[1:]
        tail_sig = bytes.fromhex(tail[0]) if tail and tail[0] else None
        tail_new = bytes.fromhex(tail[1]) if tail and tail[1] else None
        finder = {"rel": find_all_rel, "prefix": find_all_prefix,
                  "variants": find_all_variants,
                  "branch": find_all_branch}.get(mode, find_all)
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
                else:
                    if not data.startswith(sig, pos):
                        # site is not at the very first byte of the function:
                        # search the signature inside the symbol body
                        size = symbol_range(data, va)
                        done_hits = [h for h in finder(data, new)
                                     if pos <= h < pos + size]
                        hits = [h for h in finder(data, sig)
                                if pos <= h < pos + size]
                        if done_hits:
                            pos = done_hits[0]
                            state = "already"
                        elif len(hits) == 1:
                            pos = hits[0]
                        elif hits:
                            state = "ambiguous(%d)" % len(hits)
                            report.append({"name": name, "note": note,
                                           "state": state, "offset": None})
                            ok = False
                            continue
                        else:
                            state = "missing"
                            report.append({"name": name, "note": note,
                                           "state": state, "offset": None})
                            ok = False
                            continue
                    tpos = pos + len(sig) if tail_sig else None
                    done = (data.startswith(new, pos) if mode in ("rel", "branch") else
                            data[pos:pos + len(new)] == new) and (
                        not tail_sig or data[tpos:tpos + len(tail_new)] == tail_new)
                    fresh = (data.startswith(sig, pos) if mode == "rel" else
                             data[pos:pos + len(sig)] == sig) and (
                        not tail_sig or data[tpos:tpos + len(tail_sig)] == tail_sig)
                    if not done and not fresh and mode == "branch":
                        # the compared stack slot moves between builds, so only
                        # compare the opcode prefix and the branch opcode
                        done = (data.startswith(new[:3], pos)
                                and data[pos + 4:pos + 5] == new[4:5]
                                and data.startswith(new[5:], pos + 5))
                        fresh = (data.startswith(sig[:3], pos)
                                 and data[pos + 4:pos + 5] == sig[4:5]
                                 and data.startswith(sig[5:], pos + 5))
                    if done:
                        state = "already"
                    elif fresh:
                        state = "patched"
                        out[pos:pos + len(new)] = new
                        if tail_sig:
                            out[tpos:tpos + len(tail_new)] = tail_new
                    else:
                        state = "bytes-mismatch"
        else:
            done = find_all(data, new + sig[len(new):])
            todo = find_all(data, sig)
            if done:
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
