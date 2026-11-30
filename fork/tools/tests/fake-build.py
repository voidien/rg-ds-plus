#!/usr/bin/env python3
# (rg-ds-plus) A made-up build's images folder, laid out as buildroot/board/rgds/post-image.sh leaves it, for the
# release tests: fake-build.py <dir> <board> <version> [options]
#   <dir>/banana-<board>-<version>.update.tar  banana-<board>-<version>.update/{Image, <dtb>, rootfs.squashfs,
#                                              VERSION, board, sha256sums}, as post-image.sh packs it
#   <dir>/banana-<board>.img.gz                a GPT card image: banana-boot, then banana-root-a holding the same
#                                              rootfs.squashfs, then banana-root-b
# Options, each a way a release could go wrong:
#   --inner-version V  the package's VERSION file says V (a package renamed by hand)
#   --inner-board B    the package's board file says B
#   --sums-without N   sha256sums leaves out N's line (the file stays in the package); may be given more than once
#   --damaged          rootfs.squashfs changed after sha256sums was written
#   --other-image      the image holds another build's root
#   --part-name N      the image's second partition is named N
#   --gpt-signature S  the GPT header's signature is S (not "EFI PART"), its entries as they should be
#   --seed S           the noise's seed (another build)
# Nothing here is a real system: the "squashfs" is "hsqs" and noise.
import argparse, gzip, hashlib, io, os, random, struct, tarfile

ap = argparse.ArgumentParser()
ap.add_argument('dir'); ap.add_argument('board'); ap.add_argument('version')
ap.add_argument('--inner-version'); ap.add_argument('--inner-board'); ap.add_argument('--damaged', action='store_true')
ap.add_argument('--sums-without', action='append', default=[])
ap.add_argument('--other-image', action='store_true'); ap.add_argument('--part-name', default='banana-root-a')
ap.add_argument('--gpt-signature', default='EFI PART')
ap.add_argument('--seed', type=int, default=1)
a = ap.parse_args()
rnd = random.Random(a.seed)
noise = lambda n: bytes(rnd.getrandbits(8) for _ in range(n))
dtb = {'rgds': ['rk3568-anbernic-rg-ds.dtb'], 'rgds-plus': ['rk3568-anbernic-rg-ds-plus.dtb'],
       'universal': ['rk3568-anbernic-rg-ds.dtb', 'rk3568-anbernic-rg-ds-plus.dtb']}[a.board]
root = b'hsqs' + noise(300 * 1024 - 4)
files = {'Image': b'ARMd' + noise(64 * 1024), 'rootfs.squashfs': root}
for d in dtb:
    files[d] = b'\xd0\x0d\xfe\xed' + noise(4096)
sums = ''.join('%s  %s\n' % (hashlib.sha256(files[n]).hexdigest(), n) for n in ['Image'] + dtb + ['rootfs.squashfs']
               if n not in a.sums_without)
if a.damaged:
    files['rootfs.squashfs'] = root[:-1] + bytes([root[-1] ^ 1])
files['VERSION'] = ((a.inner_version or a.version) + '\n').encode()
files['board'] = ((a.inner_board or a.board) + '\n').encode()
files['sha256sums'] = sums.encode()

os.makedirs(a.dir, exist_ok=True)
top = 'banana-%s-%s.update' % (a.board, a.version)
with tarfile.open(os.path.join(a.dir, top + '.tar'), 'w') as t:
    i = tarfile.TarInfo(top); i.type = tarfile.DIRTYPE; i.mode = 0o755; t.addfile(i)
    for n, data in files.items():
        i = tarfile.TarInfo(top + '/' + n); i.size = len(data); i.mode = 0o644; t.addfile(i, io.BytesIO(data))

# the card: a protective MBR, the GPT header at LBA 1 and its entries from LBA 2, as genimage writes them (only what
# release-files.sh reads is filled in: the signature, each entry's first LBA and name)
img_root = (b'hsqs' + random.Random(a.seed + 1000).randbytes(len(root) - 4)) if a.other_image else root
LBA = 512
boot_at, root_at = 2048, 4096            # (sectors: the real card's are 16 MiB and 80 MiB in)
img = bytearray((root_at + len(img_root) // LBA + 64) * LBA)
img[510:512] = b'\x55\xaa'
img[512:520] = a.gpt_signature.encode()[:8].ljust(8, b' ')
for k, (first, name) in enumerate([(boot_at, 'boot'), (root_at, a.part_name), (root_at + 1024, 'banana-root-b')]):
    e = 1024 + 128 * k
    img[e:e + 16] = b'\x11' * 16
    img[e + 32:e + 40] = struct.pack('<Q', first)
    img[e + 56:e + 56 + 72] = name.encode('utf-16-le').ljust(72, b'\0')
img[root_at * LBA:root_at * LBA + len(img_root)] = img_root
with open(os.path.join(a.dir, 'banana-%s.img' % a.board), 'wb') as f:
    f.write(img)
with gzip.open(os.path.join(a.dir, 'banana-%s.img.gz' % a.board), 'wb', compresslevel=1) as f:
    f.write(img)
