# PACE R2 第三人初读交接

2026-12-21 · 保管者用 · [初判单](../2026-12-20/v3/third-reader.md) · [原页位置](../2026-12-20/v3/pdf-locations.json) · [临时平台实测记录](v4/form-smoke.json)

**本批已上传到正式平台项目 59。** 2026-12-21 在原平台核对项目 37、39 的标题、任务数和标注数后，新建第三人初读项目。项目配置、任务接口和完整 JSON 导出交叉核对，27/27 题内容及编号与[上传回执](pace-r2-third-reader-upload.json)一致。上传时 0 标注、0 预测。原两项目各 27 份初评均保留。内部专家顺序交接，每人完成后换密。当前 27 题待仲裁，临床 gold 为 0。

**本批入口**　使用专家平时访问标注平台的主机地址，加上 `/projects/59/data?labeling=1`。同机入口为 `http://127.0.0.1:8080/projects/59/data?labeling=1`。保管者保存本次回执副本，勿再次导入。专家仅需原平台的正常登录权限，勿向其提供 API 凭据。

## 谁能看到什么

- 项目方确认前两位是不同的内部专家，使用同一平台账号。每位完成后换密，无法再次登录回看。两批提交窗口未交叠。窗口只反映平台写入，不能推算阅卷工时，也不能由此确认浏览过哪些页面。
- 本机 Label Studio Community 1.23.0 中不同项目沿用共享账号权限。换密限制上一位人员再次进入。下一位登录时仍要遵守独立初读约定。以项目直达链接、顺序交接、独立声明和整批封存控制偏倚，记录为流程盲法。不得宣称有项目级访问隔离。此安排只适用于内部开发材料。
- 保管者在受控位置登记批次、第三位专家代号和资质、未参与出题及初评、交接时间、换密完成、是否接触他人意见与异常处置。只发本批标注直达链接和有权阅读的 8 份原文。不要转发本页、项目列表、仓库目录、原评或系统输出。原文须与封存版相符，不在任务中上传 PDF。
- 遇到破盲或不确定，第三人选择「无法确认，停止本批」，提交停止记录并立即退出。提交后界面可能切到下一个盲码，不应继续点击。保管者保留原件，核实受影响范围。当前批次不作独立初判。依受影响范围另派未暴露专家，保留偏离记录。原始材料缺页可选「材料不足，需补核」并写明原因，临床终裁前逐项补核或保留未决。
- 完成后专家退出，保管者按现行流程换密并独立导出。无需专家重新登录翻阅。整批初判锁定后，才另发脱敏仲裁材料。仲裁为一次新的分派，保管者一并提供锁定初判副本和交错排列的两份完整意见。将人员对应表与结果分存。

## 已完成的上传和回读

以下为保管者复现步骤。项目 59 已完成此步。仓库根目录为工作目录。仅在需要平台操作时使用本地配置 LABEL_STUDIO_TOKEN，可放在被忽略的 eval/benchmark/.env 内。不得将密码或令牌写进命令行、日志、交接文件或聊天。CUSTODY 为保管者指定的受控目录，评审原件不要提交到代码仓库。

```sh
umask 077
.venv/bin/python -m benchmark.qa.label_studio_review upload --kind r2-third-initial \
  --tasks-out tmp/pace-r2-third-reader-tasks.json --config-out tmp/pace-r2-third-reader.xml
.venv/bin/python -m benchmark.qa.label_studio_review upload --kind r2-third-initial \
  --receipt-out "${CUSTODY:?}/third-upload.json" --execute
```

本批只上传盲码、题面、原文导航、审核说明。上传程序回读配置、27 个任务编号和全部内容，核对零标注、零预测。仅在回读成功后使用返回的 reviewer_path。重复运行会核对同名且未开始的项目，内容不同、部分导入或已经开始时停止，不向旧项目补写。该检查不能防止多人同时建项，指定一位保管者执行。

仅供后续批次的网页导入备选。新建空白项目，粘贴 `pace-r2-third-reader.xml`，关闭跳过、空提交、预测展示，设置每题一份标注，再导入 `pace-r2-third-reader-tasks.json`。核对表单和 27 条未标注任务，**分派前**导出包含全部空白任务的完整 JSON 并绑定。该途径需保管者核实平台表单配置，不能从空白导出推断。

```sh
.venv/bin/python -m benchmark.qa.label_studio_review bind-third-initial \
  --export-json "${CUSTODY:?}/blank.json" --receipt-out "${CUSTODY:?}/third-upload.json"
```

## 收回和封存

整批导出为完整 JSON，保留任务、原始标注和时间字段。用新目录保存，不得覆盖前次原件。

```sh
umask 077
.venv/bin/python -m benchmark.qa.label_studio_review export --kind r2-third-initial \
  --export-json "${CUSTODY:?}/full.json" --receipt docs/2026-12-21/pace-r2-third-reader-upload.json \
  --output "${CUSTODY:?}/initial.json"
```

- 校验项目、题号与盲码映射、表单、唯一有效提交、停止信号、来源核查、时间与账号。任一停止记录优先于缺题报告。保留多次添加和单次粘贴的所有文本。初判与 `initial.lock-manifest.json` 分开写入，原始导出、上传回执及初判均取指纹。两件输出都齐全并独立保管后才算完成交接。
- 独立声明是专家自报。保管者另核人员交接、缺失 origin 的提交来源、回改记录和异常。指纹只能查变化。待补核项不能因导出成功直接进入评分。记录的 reserve 对应仲裁表中的 withhold_judgment。
- 后续按 [v3 手册 §1](../2026-12-20/v3/README.md)和[恢复工作单](../../eval/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/README.md)处理 9 族 449 个原始列表位置。不得向原项目写入模拟意见、自动裁决或覆盖原始初评。

## 核查依据

2026-12-21 在与本机正式服务同镜像的临时回环实例上，用全新测试账号实测。停批项目能单独提交停止记录。完整项目通过浏览器填写 27 组无医学含义的测试记录，回收 81 个测试列表位置和 1 条预置的待补核记录。网页空白绑定与 API 回读产生相同的初判文件。测试实例已清理。[实测记录](v4/form-smoke.json)保留正式导入模板指纹，不包含测试凭据或真实专家身份。仅证明流程可运转。

平台参考为 Label Studio 官方文档《Manage your projects》《Assign users to tasks》《Access tokens》《View》《Choice》及 Projects、Tasks API，访问日期为 2026-12-21。
