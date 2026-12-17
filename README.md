# CELL · Debian and language models on PlayStation 3

[Русский README](README.ru.md) · **[Read the article in English](docs/CELL.en.md)** · **[Статья на русском](docs/CELL.md)**

I built Debian for a PS3 Slim, moved the entire boot process off USB and used six of Cell’s SPUs to run two language models. The question was whether the extra computation would pay for moving data in and out of each SPU’s local store.

On TinyStories, it did. With both PPE hardware threads and AltiVec already in use, offloading the output layer to six SPUs raised generation speed from **33.265 to 45.827 tokens/s**. The same 64 tokens came back **37.8% faster** during generation.

> [!WARNING]
> The internal drive experiment **replaced the GameOS user volume** on one PS3 Slim. Region sizes and write checks are specific to that drive. Media and installation scripts can destroy data. This repository contains research source code. It does not ship an installer or a bootable image.

## Results on one console

PS3 Slim CECH-2508B · Evilnat 4.93 CEX · Petitboot · Debian Ports ppc64 big-endian · Linux 6.18.67

| Test | Result |
|---|---|
| Cold boot | Entered Petitboot using the power button. The kernel, initramfs and root file system loaded from the internal drive with USB and Ethernet disconnected. |
| Storage | 288 GiB free on ext4 in Region 1. LV1 region boundaries and permissions stayed intact. |
| Compute and memory | Two PPE threads, six SPUs, about 209 MiB RAM visible to Linux and 245 MiB of RSX video memory available as swap. Cell performed all inference. |
| TinyStories 15M, FP32 | 6.435 → 45.827 tokens/s (**7.12×**). A complete run including startup and loading fell from 10.989 to 1.965 s. |
| Qwen2.5-Coder-0.5B-Instruct | 0.04998 → 0.59825 tokens/s (**11.97×**) across changes to weight precision, memory placement and compute kernels. The PS3 computed `1024` in 9.125 s with an open session. |

Generation rates exclude the first token. The Qwen client on a Mac prepared and transferred the weights once per session (11–13 s), tokenized prompts and decoded replies. The tested build supported 64 input tokens including the template and 32 output tokens. Four simultaneous continuations reached 2.284 tokens/s **in aggregate** in a separate test.

[Measurements (CSV)](docs/measurements.csv) · [Boot and storage notes (RU)](docs/system.md) · [Inference and benchmark methods (RU)](docs/accelerator.md)

## Reading the source

| Area | Start here |
|---|---|
| [CELL_OS](CELL_OS/) | [Pinned versions](CELL_OS/configs/versions.env), [build stages](CELL_OS/scripts/build.sh), [kernel patches](CELL_OS/patches/) and [verification checks](CELL_OS/scripts/verify.sh) |
| Boot and I/O | [ELFv1 vDSO fix](CELL_OS/patches/0003-powerpc-vdso-getrandom-elfv1.patch), [drive policy tests](CELL_OS/tests/check-region-policy.py) and [HDD boot tests](CELL_OS/tests/check-r1-hdd.py) |
| [CELL_AI](CELL_AI/) | [Upstream hashes](CELL_AI/scripts/upstream.sha256), [model conversion](CELL_AI/scripts/convert.py), [PPE code](CELL_AI/src/) and [SPU tools](CELL_AI/toolchain/binutils-spu.sh) |
| Qwen | [Streaming implementation](CELL_AI/qwen/stream/) and [cross-build environment](CELL_AI/qwen/stream/Dockerfile.local) |

The source snapshot is from 15 December 2026. Development is paused. The tables summarize measurements on a single console. Some tests depend on lab files or earlier Git history that the snapshot omits. Firmware, disk images, SSH keys, network profiles, raw traces and model weights are excluded.

Review [the project notes](CELL_OS/AGENTS.md) before changing storage code. Nothing here requires running an installation script to read the results.

## SSH access for a local build

The default build needs no SSH key. It leaves SSH disabled and sets no login password or passwordless sudo rule for `cell`. **To log in, configure access before building.**

For a private lab image, copy only your OpenSSH **public** key to `CELL_OS/build/login.pub` (ignored by Git). Run the following command with a [prepared builder](CELL_OS/scripts/start-builder.sh) and a fresh work volume.

```sh
docker exec -e CELL_SSH_PUBLIC_KEY=/project/build/login.pub cell-ai-stage01 bash /project/scripts/build.sh
```

This [enables SSH](CELL_OS/scripts/ssh-access.sh) for `cell` with passwordless sudo. Use the same variable when verifying that image separately. Keep personalized images private and the private key on your client.

## Licensing

Original code and documentation are available under the [MIT License](LICENSE) unless otherwise indicated. Third-party code and files with their own license notices retain their respective terms. See [third-party notices](THIRD_PARTY.md), the [llama2.c MIT notice](CELL_AI/LICENSE.llama2.c) and [GPL v2](LICENSES/GPL-2.0-only.txt).
