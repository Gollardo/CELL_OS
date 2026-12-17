# Third-party components

The [MIT License](LICENSE) covers original code and documentation unless otherwise indicated. Third-party components, patches to upstream projects and files carrying separate notices retain their applicable licenses. The [GNU GPL version 2 text](LICENSES/GPL-2.0-only.txt) accompanies files marked `GPL-2.0-only`. The original source snapshot is `da195ab` (15 December 2026).

| Component | Source and scope |
|---|---|
| llama2.c | [Upstream revision](https://github.com/karpathy/llama2.c/tree/350e04fe35433e6d2941dce5a1f53308f87058eb) used by parts of CELL_AI. Retain the [MIT notice](CELL_AI/LICENSE.llama2.c). |
| Linux and PS3 support | [Linux licensing rules](https://www.kernel.org/doc/html/latest/process/license-rules.html). See the [spufs patch](CELL_OS/patches/0002-spufs-gang-lifetime.patch) from [PS3LINUX releng](https://github.com/ModelCitizenPS3/ps3linux-releng/tree/caf175e4fecf05cc200f8650fc2d56d425f1ab7f), the [ps3disk patch](CELL_OS/patches/0001-ps3disk-confirmed-otheros.patch) based on [setsid’s region handling](https://github.com/setsid/ps3-linux-internal-ssd/tree/c9892f1a528ff45064b826c3057951c20cf99aa3) and their file-level notices. |
| Jupiter Wi-Fi | The [fetch script](CELL_OS/scripts/wifi/source.sh) pins [PS3-Debian’s Jupiter sources](https://github.com/olin000/PS3-Debian/tree/10d0976eb4a547b06b5ffeff6d3df67288a66be3/wifi-jupiter/src). The repository includes a [compatibility patch](CELL_OS/patches/jupiter-6.18.patch). |
| QEMU | [PowerPC patch](CELL_OS/patches/qemu-10-970-cache.patch). See [QEMU licensing](https://www.qemu.org/docs/master/about/license.html) and the terms of the individual source files. |
| Model weights | [TinyStories 15M](https://huggingface.co/karpathy/tinyllamas) and [Qwen2.5-Coder](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct) are separate downloads subject to their own terms. No model weights are included. |

## Внешние материалы

[Лицензия MIT](LICENSE) распространяется на авторский код и документацию, если явно не указано иное. Для сторонних компонентов, патчей к внешним проектам и файлов с отдельными уведомлениями сохраняются соответствующие условия. Для файлов с пометкой `GPL-2.0-only` приложен [текст GNU GPL версии 2](LICENSES/GPL-2.0-only.txt).

* В основе частей CELL_AI лежит [llama2.c](https://github.com/karpathy/llama2.c/tree/350e04fe35433e6d2941dce5a1f53308f87058eb). Сохранены уведомление об авторстве и [MIT License](CELL_AI/LICENSE.llama2.c).
* Для патчей ядра следует учитывать [правила Linux](https://www.kernel.org/doc/html/latest/process/license-rules.html), GPL-2.0-only и пометки отдельных файлов. Исходные модули Jupiter glevand отмечены GPL v2. Для фрагментов эмулятора применимы [правила QEMU](https://www.qemu.org/docs/master/about/license.html). Сохраните авторские уведомления и соответствующие исходники при дальнейшем распространении производных работ.
* [TinyStories 15M](https://huggingface.co/karpathy/tinyllamas) и [Qwen2.5-Coder](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct) получаются отдельно. Снимок не поставляет веса.
* Бинарные дистрибутивы, исходные деревья Linux, QEMU, binutils, ZeroTier, Petitboot и PS3-Debian, компоненты Sony и прошивки в этот набор не включены.
