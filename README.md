# Unlimited SVG → LaTeX TikZ

把已有 SVG 转成可以编译的 LaTeX 文档。路径、填充、描边、裁剪和支持的渐变都写成 TikZ/PGF 指令，输出文件可单独复制、修改和编译。对于 PNG 或 JPEG，`image` 命令先运行百度 Unlimited-SVG，再调用同一个转换器。

**2026-12-02 实测。** 百度展示图库 87 幅 SVG 中，三种矢量转换方式合计可为 60 幅生成 TeX。按八个类别各取第一幅可转换且 TeX 不超过 500 KB 的样本，七类有合格样本；七幅均编译成功，其中六幅在原始分辨率下通过预设的前景重合度和颜色误差门槛。图表未过线，书法类无预算内样本。模型推理接口用测试脚本验证了文件交接；本机画面实测的输入为上游已经生成的 SVG。[分层实验与逐图结果](benchmarks/STRATIFIED.md)

## 安装与试用

```sh
git clone --recurse-submodules https://github.com/BassttElSevic/unlimited-svg-tikz.git
cd unlimited-svg-tikz
python -m pip install -e .
unlimited-tikz svg benchmarks/fixtures/beziers_arcs.svg -o drawing.tex
tectonic drawing.tex
```

转换已有 SVG 只需要 Python 3.10+。编译使用带有 `standalone` 和 `tikz` 的 TeX 环境。输出按原 SVG 的画布大小排版，1 CSS px 对应 0.75 bp。将独立编译的 PDF 用于论文可以保留矢量，也可把生成文档中的颜色定义和 `tikzpicture` 一并复制到加载了 TikZ 的正文。

默认命令会报告它使用的转换方式。纯几何图优先直接生成路径；包含文字时优先尝试 PATH 里的 `rsvg-convert` 或 `usvg`，用字体轮廓保留外形。某一路径不能生成源码时会尝试其余可用方式。需要直接在 TeX 中编辑文字，可传 `--native`，也可显式指定以下任一种规范化工具。

### 含文字、箭头或平铺图案的 SVG

```sh
unlimited-tikz svg figure.svg --usvg usvg -o figure.tex
```

此模式调用本机的 usvg，实测版本为 0.50.0。它先解析 CSS 和引用，把文字排版为字形轮廓，再由本项目生成 TikZ。适合中文标注、指定字体、`tspan` 和箭头标记。请安装原图使用的字体，缺字和字体替换会改变画面。轮廓可以编辑控制点；`--native` 模式支持简单 ASCII 单行文本和通用字体族，实际字形由 TeX 提供。usvg 是静态 SVG 渲染器，其自身的格式和字体支持范围仍然适用。[usvg 发行版](https://github.com/linebender/resvg/releases)

对于按浏览器习惯排版的技术图，还可用 librsvg 的 Cairo 矢量输出来取得字形轮廓，再生成 TikZ。两种排版引擎选择的替代字体可能不同。若 Cairo 将滤镜等效果栅格化，该模式会报错。

```sh
unlimited-tikz svg chart.svg --rsvg rsvg-convert -o chart.tex
```

### 从图片开始

在上游支持的 x86-64 Linux、NVIDIA BF16 GPU 环境中，按子模块 README 的 Transformers 安装段建立模型环境。从本项目环境调用：

```sh
unlimited-tikz image input.png --python /path/to/model-env/bin/python --save-svg prediction.svg --usvg usvg -o figure.tex
```

首次运行会从 Hugging Face 下载权重。Git 子模块锁定上游推理脚本，权重使用该脚本默认的模型版本。已经有上游工作区时可用 `--upstream DIR`，也可设置 `UNLIMITED_SVG_DIR` 和 `UNLIMITED_SVG_PYTHON`。每次推理有独立的临时目录；`--save-svg` 会在 TikZ 转换之前保存模型的原始预测，便于分辨图片重绘误差与格式转换误差。[锁定版本的上游安装说明](https://github.com/baidu/Unlimited-SVG/tree/7dca319d1a34bf09476d76dbb88163508fcc9793#transformers)

## 转换算法

1. **建立画布和绘图状态。** 解析视口与 `viewBox`，按文档顺序遍历形状、组和局部引用，计算继承样式、裁剪区域与仿射矩阵。普通描边随图形一起变换，组透明度通过透明组统一合成。
2. **统一路径表示。** 将相对坐标和简写控制点展开成绝对坐标。对二次贝塞尔曲线，若起点、控制点、终点为 P、Q、R，则等价三次曲线的两个控制点为 P + ⅔(Q − P) 和 R + ⅔(Q − R)。直线和三次贝塞尔直接输出。椭圆弧按 SVG 端点参数恢复椭圆中心、半径和扫角，再自适应细分为端点和切线相配的三次曲线。每段最多 45°，局部坐标的径向误差目标为 0.001；后续仿射变换会按其最大伸缩倍数放大误差。[W3C 椭圆弧实现说明](https://www.w3.org/TR/SVG/implnote.html#ArcImplementationNotes)
3. **恢复绘制方式。** 独立处理填充规则、描边、虚线及透明度。对支持的线性/径向渐变，计算局部曲线边界和渐变坐标映射，用路径裁剪原生 PGF shading。对经 usvg 展开的用户空间图案，在逆变换下计算可见区域涉及的图块，只复制该范围，并按原外形及单块边界裁剪。[PGF 渐变](https://tikz.dev/base-shadings)
4. **用两条独立渲染链检查结果。** 一边用 librsvg 渲染原始 SVG，另一边实际编译生成的 TeX，再用 Poppler 渲染 PDF。比较画布大小、前景交并比和前景颜色误差。官方图库覆盖率另行统计。[基准、实测结果及复现命令](benchmarks/README.md)

## 支持范围

| 输入 | 处理 |
| --- | --- |
| path 的全部标准命令，矩形、圆、椭圆、折线、多边形等 | 原生 TikZ 路径 |
| 组、仿射变换、局部 use、嵌套 SVG、基本 CSS、单个形状的用户空间裁剪 | 按绘图状态展开 |
| 线性和径向渐变填充 | 原生 PGF 着色，支持的范围见实现和基准 |
| 字形轮廓、平铺 pattern 填充、marker | 建议使用 `--usvg`，再转换展开后的图形 |
| 滤镜、蒙版、嵌入位图、复杂裁剪、部分渐变模式 | 原生后端遇到未实现的可见效果会报错。可保留 SVG 继续编辑 |

转换针对 SVG 中已经存在的几何和样式。它不会从轮廓还原电路元件名称、坐标轴数据或原始数学公式。像素基准测的是 SVG 到 TikZ 这一步，模型重绘输入照片时产生的误差需要单独评估。

## 开发与验证

```sh
python -m pip install -e ".[benchmark]"
python -m unittest discover -s tests -v
python benchmarks/compare.py
python benchmarks/compare.py --usvg usvg benchmarks/optional/pattern.svg
```

Python API 提供 `from unlimited_svg_tikz import convert_svg`。传入 SVG 字符串，返回完整 LaTeX 源码；调用方可捕获 `ValueError` 获取转换失败的原因。
