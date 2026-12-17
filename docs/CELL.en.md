# How I built Debian for the PlayStation 3 and ran two language models on it

*CELL · PlayStation 3 Slim CECH-2508B · December 2026*

I picked up a PlayStation 3 Slim in late October. I already had a PS3 Fat for games, so I thought I might turn the second console into a small home server. While I was figuring out how to install Linux, I started wondering what would happen if I ran a language model on the PS3. How fast could it generate text?

What interested me most was the Cell processor. Its main core, the Power Processing Element (PPE), runs ordinary programs. Linux on the PS3 also gives me access to six Synergistic Processing Units (SPUs). Spawning more threads won’t put them to work. Each SPU needs its own code, and I have to arrange for the data to reach its local store. Would the time saved by running the calculations in parallel cover the cost of moving the data?

## Why I built my own Debian system

The console came with stock firmware. I used the PS3’s built-in browser to install Evilnat custom firmware, then installed Petitboot, a bootloader that lets me start Linux from a menu.

The first system I booted from external storage was Fedora Live. All six SPUs showed up straight away. For the experiments I wanted a Debian build with a recent Linux kernel so I could modify drivers and try them on the console. I put Debian on a separate USB drive and kept Fedora as a fallback.

Cell’s main core runs PowerPC instructions, so I used [Debian Ports for ppc64](https://wiki.debian.org/PPC64) and Linux 6.18.67. The programs I tested under QEMU ran fine. On the PS3, several of them died immediately with an illegal instruction.

Every crash pointed to the same four bytes — `7f 45 4c 46`. Those are the first bytes of an ELF executable. The processor was trying to execute the file header.

![The same four bytes in the crash messages for udevadm and systemd](figures/vdso.jpg)

*`udevadm` and `systemd` crashed at different addresses. Both dumps show `7f454c46` in angle brackets.*

The fault addresses led me to two bad branches in the vDSO, a small library the kernel maps into every process. Both branches landed at the very start of the library, right on the ELF header.

It came down to a dot at the start of a function name. In this build, the compiler referred to `.__arch_chacha20_blocks_nostack`. The assembly code defined only the name without the dot. I added the dotted name as an alias for the same function and rebuilt the kernel. Both branches now landed in the function body. Debian booted from USB.

## Moving Debian to the internal hard drive

My next step was to move Debian onto the PS3’s internal drive. I couldn’t get the recovery menu to allocate space for Linux, so I booted from USB and checked which parts of the drive Linux could see.

The PS3’s LV1 hypervisor controls access to the disk. It divides the disk into regions. My console had no dedicated Linux region, but Debian could see Region 1, the nearly 296 GiB that GameOS, the PS3’s native operating system, used for user data.

I still had the Fat for games, so I decided to install Debian in Region 1. **That meant losing the GameOS user data on the Slim.** First I needed to find out whether LV1 would let me write there with the existing region boundaries and permissions.

I backed up the first 4 GiB of Region 1 and modified the `ps3disk` driver to allow writes only inside that window. I started with a single sector. I wrote 512 bytes, read them back and restored the original contents. After a power cycle, all 4 GiB matched the backup.

That settled the question of write access. I left the LV1 region boundaries and permissions alone, replaced the GameOS file system with ext4 and installed Debian. I started with a 1 GiB file system. Once I knew the system could boot and save files, I expanded ext4 almost to the end of the region. The installation left 288 GiB free.

![The PS3 hard drive before and after installing Debian in Region 1](figures/hdd-en.png)

*I used all but the last 4 KiB of Region 1 for ext4. The installer keeps its state in that last block.*

Debian was running from the hard drive, but I still couldn’t pull the USB stick. Petitboot was loading the Linux kernel from it every time I turned on the PS3.

![Linux running from USB while the installer checks VFLASH and Region 1](figures/linux-hdd.jpg)

*The Linux kernel is running. Before copying the boot files, the installer checked the VFLASH system area and sampled five locations in Region 1, including the last block.*

Petitboot runs its own Linux kernel, much older than the one I had built. Could it read the ext4 file system I had just created? I opened a shell in Petitboot and listed `/boot`. The files were there. I moved the kernel, the initial RAM file system and the bootloader configuration to the hard drive.

I shut down the PS3, removed the USB stick and held down the power button as if I were entering recovery mode. On this console that brought up Petitboot. Fifteen seconds after the `R1MAINT` entry appeared, Debian started booting from the hard drive. Later I adapted the driver for the built-in Wi-Fi and repeated the cold boot with both the USB stick and the Ethernet cable unplugged.

## The first story on Cell

Linux could see about 209 MiB of RAM. For my first test I chose TinyStories 15M, a small language model trained on children’s stories. The file containing its parameters, or weights, was about 58 MiB. The whole model fit in memory.

I adapted [llama2.c](https://github.com/karpathy/llama2.c/tree/350e04fe35433e6d2941dce5a1f53308f87058eb) to run the model. My PowerPC build was big-endian, so I had to swap the byte order of the numeric fields in the model and vocabulary files. On December 13 the PS3 completed *Once upon a time* for the first time. Here’s how the story began.

> Once upon a time, there was a little girl named Lily. She loved to play outside in the sunshine. One day, she saw a big, red ball in the sky. It was the sun!

All six SPUs sat idle while the PS3 was telling Lily’s story. The PPE alone managed about 6.4 tokens per second. A token can be a word, part of a word or a punctuation mark. Using both hardware threads on the PPE and its AltiVec vector instructions brought that up to 33 tokens per second.

I picked the last stage of the calculation for the SPUs. To choose the next token, the model scores 32,000 candidates. Each score can be computed independently. I divided the work among six SPUs and ran the test again. The story came out more slowly than it had on the PPE alone.

Each SPU had to wait for the next block of data to arrive in its local store. Double buffering helped. While the SPU worked on one buffer, the direct memory access (DMA) controller filled the other. Then the buffers swapped roles. I saved a little more time by distributing the work more evenly.

| TinyStories 15M | Tokens/s | Total time (s) |
|---|---:|---:|
| Original PPE code | 6.435 | 10.989 |
| PPE, two threads and AltiVec | 33.265 | 2.472 |
| PPE and six SPUs, double buffering | 44.495 | 2.009 |
| After load balancing | **45.827** | **1.965** |

*Medians of five runs with the same prompt and a warm cache. I measured generation speed after the first token. Total time includes program startup and model loading.*

The same 64 tokens now took under two seconds, down from eleven. The text matched character for character. Optimizing the PPE accounted for most of the gain. Adding six SPUs raised the generation rate by another **37.8%**.

## Two and a half minutes for four digits

After TinyStories I wanted to try a model that could do some work with code. I chose [Qwen2.5-Coder-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct), with about 494 million parameters. The weights took up 942 MiB. I still had 209 MiB of RAM. My first attempt read the file from disk in chunks.

I asked what `print(2**10)` would output. The answer was correct — `1024`. It took the PS3 153.55 seconds to compute it. For every new digit the console read nearly a gigabyte from disk all over again.

I reduced the weights from 16 bits to 4. The result, including the scale factors needed to unpack the weights, came to 250.4 MiB. Even if Linux had given the program every byte of RAM, I would still have been about 41 MiB short.

That’s where the RSX graphics processor’s video memory came in. Linux already had a working `ps3vram` driver that let me use it as swap. I could keep part of the weights in video memory and request upcoming blocks in advance. I moved weight unpacking and matrix multiplication to the SPUs. Cell did all the model computation.

| Computing the answer `1024` | Tokens/s | Time (s) |
|---|---:|---:|
| 16-bit, hard drive, PPE only | 0.050 | 153.55 |
| 16-bit, PPE and SPUs, vectorized unpacking | 0.071 | 82.59 |
| 4-bit, PPE and SPUs, RAM and video memory | **0.598** | **9.125** |

*Each run produced the same answer. The 16-bit results are medians of three runs. The two 4-bit runs took 9.118 and 9.131 seconds. I measured generation speed from the first digit to the end-of-sequence token.*

Those nine seconds cover computation on the PS3. At the start of each session, a client on my Mac spent another 11–13 seconds preparing the weights and sending them over the local network. After that, the Mac only converted text to tokens and decoded the reply.

I wanted to know whether the engine was still reading from the hard drive. I checked the disk read counter over 30 generation steps. During the intervals when the engine was running, the counter didn’t move by a single byte.

## What I ended up with

I turn on the PS3 and enter Petitboot. From there the console boots Debian from the internal hard drive and connects to Wi-Fi on its own. I have **288 GiB of free space** where the GameOS user volume used to be. The region boundaries and access permissions are unchanged.

I connect from my laptop over SSH. I can run my own code on **both PPE hardware threads and six SPUs**, monitor their activity and read the temperatures of Cell and RSX. My code decides which part of a matrix each SPU processes and when to send the next block. I use **245 MiB of RSX video memory** for swap. Both models run entirely on Cell.

| Model | Initial tokens/s | Final tokens/s | Speedup |
|---|---:|---:|---:|
| TinyStories 15M | 6.435 | **45.827** | **7.12×** |
| Qwen2.5-Coder 0.5B | 0.04998 | **0.59825** | **11.97×** |

Qwen’s nearly twelvefold speedup includes the switch to 4-bit weights, eliminating hard drive reads during generation and moving computation to the SPUs. With the session already open, the console computed `1024` in **9.1 seconds, down from 153.6**. This build handled up to 64 input tokens including the chat template, with room for another 32 tokens in the reply.

TinyStories let me measure what the six SPUs contributed. Two PPE threads with AltiVec already managed 33.3 tokens per second. Once the SPUs took over scoring the candidates, the PS3 produced the same 64 tokens of Lily’s story at 45.8 tokens per second. Even after paying the cost of moving the data, I gained **another 37.8%** in generation speed.
