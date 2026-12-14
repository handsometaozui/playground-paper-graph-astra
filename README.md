# Paper Graph · 可回查的双论文知识图谱

版本 1.0.0 ｜ Python 3.10+ 标准库 ｜ 无网络调用 ｜ [维护与反馈](https://github.com/handsometaozui/playground-paper-graph-astra/issues)

**同一技术名可以指同一概念，同一个样品名却可能指不同试件。** 这个工作流把跨篇概念、研究内对象、带条件的关系和原文证据放在同一张有向多重图中。读者可以从回答回到图中节点、关系、论文、JATS 段落和连续短引。

## 运行完整示例

下载本目录，在这一层运行。Windows 可用 python 替换 python3，建议启用 UTF-8。trial 是一个新目录。

```bash
python3 example.py trial
python3 kg.py --base trial inspect
python3 kg.py --base trial find 'Panel R' --source A
python3 kg.py --base trial query Q3
python3 kg.py --base trial check
```

example.py 写入两篇**虚构示例**和同内容的汇总索引。示例中的 DOI 字符串和段号只作测试夹具。它用普通命令加载 13 个节点、8 条边及 6 个查询，故意注入错误，再恢复正确版本。trial/work/revision-001.json 可用作编辑模板。trial/output/report.md 是参考图谱的阅读入口，graph.graphml 可导入图工具。

| 输入片段与问题（示例） | 结果（示例） |
|---|---|
| A 的 p1 写有 “Trial A uses infrared thermography (IRT) on Panel R.”，B 的 p1 也提到 infrared thermography 和 Panel R | 共用方法 M，A 与 B 的样品分别为 PA 与 PB |
| Q1 两项研究都使用了哪种方法 | M。e1 与 e2 分别有 A、B 的 p1 证据 |
| Q2 室外测量得到什么温度 | e5 将 PA 与 18 °C 相连，回到 A 的 p2 |
| Q3 B 到其测量结果的路径 | TB → M → PB → VB，仅用 B 的 e2、e4、e6 |
| Q4 能否证明风引起降温 | unknown。原文仅支持相关，对应 e7 只在 context_only 中出现 |
| Q5 AX 指什么 | ambiguous。XA 是仪器，XB 是方案，分别展示原句 |
| Q6 两篇论文分别对哪个样品使用了 IRT | A 的 PA 与 B 的 PB 按来源分列，不能把读数合并 |

查询模板示例。可作为 put 的 queries 数组元素，或在命令行以单个 JSON 字符串传给 query。

```json
{"id":"Q3","question":"B 到读数有什么连接路径？","mode":"path","node":"TB","to":"VB","source_id":"B","hops":3}
```

以下节选展示返回结构。

```json
{"id":"Q3","executed":true,"status":"qualified","nodes":["M","PB","TB","VB"],"edges":["e2","e4","e6"],"paths":[{"nodes":["TB","M","PB","VB"],"edges":["e2","e4","e6"],"sources":["B","B","B"]}]}
```

## 替换为自己的材料

在 study/input 放 case.json、task.md、语料清单和段落 JSON，建议用示例的 input 作为结构参考。先 inspect，再 scan。--base 必须在子命令之前。平台不加 --base，固定用 /input、/app/work、/app/output。

```bash
python3 kg.py --base study inspect
python3 kg.py --base study scan
python3 kg.py --base study find --section 'Methods|Results'
python3 kg.py schema
python3 kg.py --base study put study/batch.json
python3 kg.py --base study check
```

Agent 或标注者负责按 SKILL.md 创建 batch.json，决定主题、识别实体、写语义关系、审阅匹配候选及解释结果。脚本只以真实引文建立指定关系。默认识别 corpus-manifest.json、primary-material.json、secondary-material.json、material.json。原文的不同格式只记录为副本。清单来源哈希来自输入，audit.files 是本地对实际文件计算的 SHA-256，二者所指对象可能不同。

**非标准结构**可将下列示例改成真实文件名、字段和来源映射，保存为 study/map.json，再用 `scan --config study/map.json`。files 定义本次全部段落来源。path 是从 JSON 根依次访问的字段或数组索引。source_id 必须来自清单。只有明确知道文件只含一篇并核实来源时才设 bind=true 强制绑定。混合文件不要强绑。sources 可按清单补充实际可见的元数据，locator 记录依据。

```json
{
  "files":{
    "a.json":{"path":["article","content"],"source_id":"A","id_field":"pid","text_field":"body_text"},
    "b.json":{"source_id":"B","id_field":"jats_id","text_field":"text"},
    "combined.json":{"aggregate":true,"source_field":"sid","id_field":"pid","text_field":"text"}
  },
  "sources":{"A":{"locator":"corpus-manifest.json / sources[0]"}}
}
```

若已扫描且尚无标注，用 --reset 重建。汇总索引不读取根书目作为所有论文信息。优先独立文件，叠加带来源的段落。汇总缺来源时，只有段号和文本同时唯一命中已知来源才可归属。相同双键的异文会隔离，回看原文后可显式选择可信的输入文件，并在 limits 说明处理。若原始文件无组织方段号但汇总有，采用汇总定位并单独核实正文。xml 子命令读取原 XML 指定元素，不生成伪页码。缺文献、段落或图像时报告受限位置；该版本只把结构化段落作为可引用语料，不提供 PDF OCR。

## 批次、字段与复核

| 组 | 定义 |
|---|---|
| nodes | id、label、type、refs。level 默认 local。跨篇时须显式 concept 和 merge_reason。aliases 为真实表述数组，需 alias_reason 或 merge_reason。输出 attested 记录每篇命中的表述。strength 可取 direct、indirect、uncertain |
| edges | id、source、relation、target、condition、why、refs。比较关系需 metric。value、unit、qualifiers、statement 可补充口径。所有引文来自独立的一篇，source_id 自动回填 |
| refs | `来源号\|段落号::精确短引` 或带 source_id、paragraph_id、quote 的对象。重复内容用 occurrence 从 1 计，role 取 support、context、method、counter。支持 locator 补充位置。输出 evidence 中 start/end 是 JSON 正文的 Unicode 码点半开区间，从 0 起，不做引文改写，paragraph_sha256 指向原始段文本 |
| decisions | id、nodes 二元数组、action、reason。separate 表示证实不同，unresolved 表示未确定，related 表示有关联但不能合并。合并以共享节点表示，输出 alignments 还记录单篇别名及两边证据 |
| gaps、limits | gaps 是带 id、item、scope、reason 的未报告或证据不足条目。limits 为当前完整限制列表 |
| coverage、fields | 问题到 ID 数组的覆盖表，及原始输出合同的补充值。fields 中 `@graph`、`@queries`、`@item.Q1` 等完整字符串可动态展开，支持嵌套 |
| status、reason、change | 每批默认 partial，交付时明确写状态及原因，change 写变动理由。按影响记录新增、更新和移除的 ID 与指纹 |

类型与方向由 graph.py 的 TYPES 和 REL 定义，运行 schema 获取完整词表。例如 uses 为使用者指向所用对象，instance_of 为实例指向概念，evaluated_on 为方法指向数据集，outperforms 为优势方指向参照方。无匹配谓词时用 other 加 relation_label。strength 取 direct、secondary、hypothesis、indirect、conflict、uncertain。polarity 取 positive、negative、not_significant、uncertain。分数高低不必然等于性能优劣，要核对指标方向。

错误与待复核项见 audit.json。直接关系原则上需引用双端名称，代词可补 context。比较、疑似因果升级、否定、数字错配等提示需要回读。确认后在同一条边上补具体 review。错误边留在 work/state.json，不进入查询。来源或索引改变时 check 失败。语义蕴含、别名同一性、单位换算及结论是否可跨研究推广不能只靠程序判定。

每批同 ID 整条替换，其他记录保留。`remove` 可按组删除 ID。增量加入论文用 `scan --extend --config study/map.json`，保留旧段号、原文、文献标识和节点 ID。再 put 新记录。合并保留一个原 ID，补齐各篇证据，更新受影响的边与查询，移除冗余 ID 并写 change。旧文变化须新建项目复核。重放按相同输入、scan 参数及 revision 文件顺序执行。

## 查询与导出

- select 组合过滤。neighbors 查节点的入边或出边。shared 查共用概念，当指定关系时核查该关系至少出现于两个来源。compare 根据 source_id 分组。path 搜索简单路径，默认同篇，hops 为 1–5。cross=true 仅用于探索跨篇连接。
- node 与 to 优先匹配 ID，否则匹配标签和别名；同名多义返回候选。direction 支持 out、in、both，path 默认 out，其余默认 both。relation、source_id、polarity、strength 取精确值。type 限制起点类型，target_type 是原始边客体类型，where 在条件和指标中匹配。limit 默认 60，最高 500。检查 truncated，必要时限定范围。每个问题用不同的查询条件，临时 query 不改变已保存结果。
- graph.json 是带证据的参考图，graph.graphml 为有向多重图，record 保存完整 JSON。nodes.csv、edges.csv 可筛选和复用。queries.json 保存实际选择器、节点边 ID、路径、按来源分组和证据。report.md 提供可编辑阅读稿。result.json 优先遵循案例合同，check 支持常见字段表及部分嵌套 JSON Schema，复杂约束另行核实。
- kg.py 为入口，corpus.py 管理材料，graph.py 管理证据与查询，contract.py 复用同一作者的 [Claim Evidence](https://github.com/handsometaozui/playground-claim-evidence-astra) 合同辅助模块，example.py 是独立自测。反馈请提供可分享的最小片段、依赖版本、实际命令和预期结果。
