# SVG → TikZ 渲染验证

在仓库根目录运行。Python 环境需要 Pillow 和 NumPy，命令行需要
`rsvg-convert`（librsvg）、`pdftoppm`（Poppler），以及 Tectonic 或安装了
TikZ、standalone 的 pdfLaTeX。

```sh
python -m pip install numpy pillow
python benchmarks/compare.py
python benchmarks/compare.py --keep renders
python benchmarks/compare.py --usvg /path/to/usvg illustration.svg
```

脚本使用 librsvg 在白底上渲染原 SVG，再将转换器生成的完整 TeX 文档编译成 PDF，
用 Poppler 栅格化首页。默认每个 SVG 像素对应 3×3 个输出像素，PDF 采样率为 288 dpi。
指定 `--usvg` 后，只有传给转换器的 SVG 会经过规范化，参照图始终来自原始文件。

- **画布尺寸**。长或宽相差超过 1 像素即失败。不同渲染器的取整可能使最右列或最下行
  差 1 像素，这时只向右或向下补白，不缩放、不移动或配准。
- **fg-IoU**。在任一 RGB 通道低于 245 的像素上建立前景掩膜，计算两幅图前景的交集
  与并集之比，越接近 1 越好。
- **fg-MAE**。在两幅图前景的并集内，计算 RGB 三个通道的平均绝对误差，除以 255，
  越低越好。大片空白不参与平均。

默认门槛为每张图 fg-IoU ≥ 0.94 且 fg-MAE ≤ 0.03。门槛是回归检测标准。
测量结果取决于图像内容、分辨率、字体和渲染器。白底下测试无法区分白色与全透明像素；
像素相近也无法验证文字编码、矢量图层或对象的语义一致性。

常规样例覆盖基本图形、混合路径命令、虚线与填充规则、带描边的非均匀仿射
变换、裁切与视口、符号复用与组透明度、渐变色与渐变透明度。`--keep` 会在新目录中保留 SVG 参照图、
生成的 TeX、编译的 PDF 和 PNG，可用于定位误差。可将需要验证的文件作为位置参数传入。

在下述工具版本下，8 个常规样例全部通过默认门槛，前景 IoU 为 0.9722–1.0000，
前景颜色 MAE 为 0.0007–0.0068。其中虚线与复合路径样例的前景 IoU 最低。

## 复测上游案例

以下案例来自项目组公开的[展示图库固定版本](https://github.com/Unlimited-SVG/Unlimited-SVG.github.io/tree/af72e7fa1dae1b403ddbd2aef156fc0a9e672706/case-gallery)。
在仓库根目录执行。稀疏检出只取源 SVG 和索引。将 `/path/to/usvg` 换为本机可执行文件。

```sh
git clone --filter=blob:none --no-checkout https://github.com/Unlimited-SVG/Unlimited-SVG.github.io.git gallery
git -C gallery sparse-checkout set --no-cone '/case-gallery/assets/*.svg' '/case-gallery/catalog.json'
git -C gallery checkout --detach af72e7fa1dae1b403ddbd2aef156fc0a9e672706
python benchmarks/coverage.py gallery/case-gallery/assets --csv native.csv
python benchmarks/coverage.py gallery/case-gallery/assets --usvg /path/to/usvg --csv normalized.csv
python benchmarks/coverage.py gallery/case-gallery/assets --rsvg rsvg-convert --csv cairo.csv
python benchmarks/compare.py gallery/case-gallery/assets/8f29fb2d7c1bc86ad75fcd42.svg gallery/case-gallery/assets/a57ddd631d9be1ba224aabc1.svg
python benchmarks/compare.py --usvg /path/to/usvg gallery/case-gallery/assets/19b91e6de685bbdb5e95a5f0.svg gallery/case-gallery/assets/8e62a6a40918565e253bd4b4.svg
python benchmarks/compare.py --usvg /path/to/usvg benchmarks/optional/pattern.svg
python benchmarks/compare.py --rsvg rsvg-convert gallery/case-gallery/assets/4b11f9f9011579b2beaa802b.svg gallery/case-gallery/assets/dfd833fde0e616d19bf7d23d.svg
```

### 源码生成覆盖率

87 个未修改的展示 SVG 中，直接转换生成 8 个 TeX 文档，使用 usvg 0.50.0 规范化后生成
60 个。规范化模式的 27 次拒绝包括 19 个滤镜、1 个蒙版、5 个超出 8192 块上限的
重复图案、1 个渐变模板和 1 个不支持的绘制属性。每个文件按第一个失败原因计数。
在同一批 87 张图上，librsvg/Cairo 路线生成 26 份源码；其余 61 张中，24 张遇到蒙版，
22 张在中间 SVG 中出现位图，15 张遇到不支持的渐变模板。三条路线生成成功的并集为 60 张。
这个指标只要求转换器成功返回完整文档，每份源码的编译时间及渲染误差需另行测量。

### 实际编译的定向样例

下表选用上游规模较小且各自含有待验证特性的文件。参照图由 librsvg 2.60.2 渲染，
编译使用 Tectonic 0.17.0，PDF 渲染使用 Poppler 26.11.0，每个方向放大 3 倍；
结果未针对展示图库的类别频率加权。

| 图库标题 | 文件名 | 转换方式 | fg-IoU | fg-MAE |
|---|---|---|---:|---:|
| Chemical structure · 01 | `8f29fb2d7c1bc86ad75fcd42.svg` | 原生 CSS 类、路径 | 0.9955 | 0.0053 |
| Heated water-bath apparatus | `a57ddd631d9be1ba224aabc1.svg` | 原生嵌套视口、裁切 | 0.9680 | 0.0214 |
| Chemical structure · 03 | `19b91e6de685bbdb5e95a5f0.svg` | usvg 文字轮廓 | 0.9874 | 0.0147 |
| Two arrangements of unit cubes | `8e62a6a40918565e253bd4b4.svg` | usvg 规范化后绘制渐变 | 0.9968 | 0.0122 |
| Net profit and growth | `4b11f9f9011579b2beaa802b.svg` | librsvg/Cairo 文字轮廓 | 0.9762 | 0.0145 |
| Research architecture diagram · 01 | `dfd833fde0e616d19bf7d23d.svg` | librsvg/Cairo 文字轮廓 | 0.9898 | 0.0053 |

`--rsvg` 用 librsvg/Cairo 输出的矢量 SVG 作为 TikZ 转换输入，若出现嵌入位图则拒绝。
此路线与 SVG 参照图共用 librsvg 的字形选择、排版和 SVG 解释；基准测量了
该排版结果经过 TikZ 和 PDF 后的误差，不涵盖不同浏览器之间的字体差异。
对同一张利润图，3× 下用 usvg 时得到 0.8905 / 0.0882，未达到门槛，
运行日志报告了 Arial 字形回退。降低到 1× 时，用 librsvg/Cairo 也只得到
0.9363 / 0.0420，仍未通过。细线和小字在不同采样分辨率下的成绩应分别比较。

独立的自制图案 `benchmarks/optional/pattern.svg` 经 usvg 规范化后，fg-IoU 为
0.9941，fg-MAE 为 0.0097。
