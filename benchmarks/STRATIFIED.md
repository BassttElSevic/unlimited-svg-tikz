# 上游图库分层渲染实验

2026 年 12 月 2 日，在上游图库的 8 个类别中分别按目录顺序取样。默认自动转换流程和固定 usvg 的基线流程选中了相同的 7 幅图。7 幅均完成编译，6 幅同时满足前景 IoU ≥ 0.94 和前景归一化 RGB 平均绝对误差 ≤ 0.03。图表在默认流程中误差较小，仍未达到阈值。书法类没有预算内样本，基线加大预算后的补测耗尽了 TeX 内存。[上游目录快照](https://github.com/Unlimited-SVG/Unlimited-SVG.github.io/blob/af72e7fa1dae1b403ddbd2aef156fc0a9e672706/case-gallery/catalog.json)

## 取样与测量

逐个读取每类目录项。每种流程各自跳过无法生成源码及源码超过 500,000 字节的项，选中第一个合格项。选中后，即使编译或比对失败也保留该项。每幅的参考渲染、编译、PDF 栅格化合计限时 60 秒，最多同时处理 3 类。单类单样本和源码预算都限制结论，不能用此结果估算整库通过率。

参考图直接用 librsvg 将上游原始 SVG 以 1 CSS 像素对应 1 图像像素渲染到白底。转换图由 Tectonic 将 TikZ 编译为 PDF，再以 Poppler 的 96 DPI 输出。两图任一 RGB 通道小于 245 的像素为该图前景。IoU 比较两图前景交集与并集。颜色误差在并集上统计三个通道的平均绝对差，并除以 255。该方法会计入文字轮廓、抗锯齿和字体差异。

## 默认自动转换流程

原生路径直接读取 SVG。usvg 和 rsvg 两条路径先将图形规范化，再生成 TikZ。rsvg 的规范化阶段与参考 SVG 渲染均使用 librsvg，最终 TikZ 的独立编译与栅格化均使用 Tectonic 和 Poppler。下列顺位与样本 ID 和基线表一一对应。

| 类别 | 选中顺位 | 实际路径 | TeX 字节数 | 前景 IoU | RGB 误差 | 结果 |
|---|---:|---|---:|---:|---:|---|
| 自然 | 9 | usvg | 171,583 | 1.0000 | 0.0035 | 通过 |
| 场景 | 8 | 原生 | 100,020 | 1.0000 | 0.0018 | 通过 |
| 人物 | 1 | 原生 | 158,855 | 1.0000 | 0.0033 | 通过 |
| 书法 | — | — | — | — | — | 6 项转换失败，1 项超限（1,749,943 字节） |
| 科学 | 1 | rsvg | 86,388 | 0.9996 | 0.0031 | 通过 |
| 架构 | 1 | rsvg | 329,411 | 0.9703 | 0.0174 | 通过 |
| 图表 | 2 | rsvg | 328,757 | 0.9363 | 0.0420 | 未通过 |
| CAD | 1 | usvg | 448,978 | 0.9759 | 0.0146 | 通过 |

## 固定 usvg 的基线流程

| 类别 | 目录顺位（从 1 起）及样本 ID | TeX 字节数 | 前景 IoU | RGB 误差 | 结果 |
|---|---|---:|---:|---:|---|
| 自然 | 9 · `4ddd674dbd58765b726a0d8e` | 170,907 | 1.0000 | 0.0035 | 通过 |
| 场景 | 8 · `49f3939e2188930095dd78c3` | 86,487 | 1.0000 | 0.0018 | 通过 |
| 人物 | 1 · `e9fce4062c5047f6fa866e32` | 149,317 | 1.0000 | 0.0032 | 通过 |
| 书法 | 7 个候选均跳过 | — | — | — | 无合格项 |
| 科学 | 1 · `364cf0115f240fe1d2f924f9` | 30,955 | 0.9996 | 0.0031 | 通过 |
| 架构 | 1 · `dfd833fde0e616d19bf7d23d` | 332,944 | 0.9680 | 0.0184 | 通过 |
| 图表 | 2 · `4b11f9f9011579b2beaa802b` | 383,608 | 0.8587 | 0.1038 | 未通过 |
| CAD | 1 · `6a547248066a586bb4b8fffa` | 441,852 | 0.9759 | 0.0146 | 通过 |

自然类先跳过 3 个超限项、5 个使用滤镜的项，场景类跳过 2 个超限项、4 个使用滤镜的项和 1 个不支持的渐变绘制项。图表类第 1 项使用滤镜。书法类 4 项超过了 8,192 个图案平铺单元的实现上限，1 项要求蒙版，1 项引用了转换器无法解析的绘制模板，1 项能生成 1,708,751 字节源码。复现脚本会在结果目录写出每个跳过项的 ID 及错误。

## 两个未通过的类别

图表“Net profit and growth”包含中文文字、坐标轴和细折线。对该图做中间结果对照，用同一 librsvg 渲染原始 SVG 和 usvg 轮廓化 SVG，IoU 为 0.9153、颜色误差为 0.0625。轮廓化 SVG 对比编译后的 TikZ，分别为 0.9332 和 0.0486。usvg 报告将 Arial 回退为 DengXian，两段处理均引入像素差异。

书法类补测仅将字节预算提至 2,000,000，选中了第 7 幅“An open manuscript” (`016eaec2fdbd991268f42273`)。Tectonic 在源码第 24,257 行报出 `TeX capacity exceeded, sorry [main memory size=5000000]`，因此该样本没有图像误差结果。

## 复现

本次使用 usvg 0.50.0、librsvg 2.60.2、Tectonic 0.17.0+20260731、Poppler 26.11.0 及 Windows 本机字体。系统字体不同会改变轮廓化结果和部分样本的源码长度。下列命令需要图库中原始 SVG 文件，结果目录必须是新目录。

```shell
git clone https://github.com/Unlimited-SVG/Unlimited-SVG.github.io.git gallery
git -C gallery checkout af72e7fa1dae1b403ddbd2aef156fc0a9e672706
python benchmarks/stratified.py gallery/case-gallery/catalog.json --auto --output auto-run
python benchmarks/stratified.py gallery/case-gallery/catalog.json --usvg usvg --output run
python benchmarks/stratified.py gallery/case-gallery/catalog.json --usvg usvg --output supplement --category calligraphy --max-bytes 2000000
```

如果 Tectonic 资源已缓存，可添加 `--only-cached`。有任一类别未达到阈值、发生错误或没有合格项时，脚本仍会写出渲染中间文件和完整的 `results.json`，并以状态码 1 结束。
