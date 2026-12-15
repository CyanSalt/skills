# Report example

## Input

“Update the dependencies of this pnpm ESLint preset.” The preset enables `no-unmodified-loop-condition`. ESLint 10.9.0 adds the optional `checkConditionalExpressions` setting; `eslint-flat-config-utils` is compatible and has been saved at 3.2.0. A second rule supplier has no published change notes for the target. The last saved lint and test checks passed. The second supplier name below is illustrative.

## User-facing output

The HTML starts with **版本更新状态** and keeps the headings, tables, and text in the order shown below.

```md
## 版本更新状态

| 包名 | 当前版本 | 最新版本 | 是否已升级 |
| --- | --- | --- | --- |
| eslint | 10.8.0 | 10.9.0 | ❌ 已启用的循环条件规则有新选项，等你确认后再升级。 |
| eslint-flat-config-utils | 3.1.0 | 3.2.0 | ✅ |
| eslint-plugin-example | 1.0.0 | 1.1.0 | ❓ 上游没有公布新版的变更说明，暂时无法确认现用规则是否受影响，先保留原版本。 |

## 插件规则变化

### eslint（10.8.0 → 10.9.0）

<table>
<thead><tr><th>规则（链接）</th><th>变化版本</th><th>变化</th><th>示例</th></tr></thead>
<tbody>
<tr><td><a href="https://eslint.org/docs/latest/rules/no-unmodified-loop-condition">no-unmodified-loop-condition</a></td><td>10.9.0</td><td>开启新选项后，三元循环条件的各分支都会检查变量是否有更新。</td><td><span>设置：<code>checkConditionalExpressions: true</code></span><pre><code data-language="javascript">// ✅&#10;let foo = 0, bar = 1, baz = 2;&#10;while (foo ? bar : baz) { foo += 1; bar += 1; baz += 1; }&#10;// ❌&#10;let foo = 0, bar = 1, baz = 2;&#10;while (foo ? bar : baz) { foo += 1; }</code></pre></td></tr>
</tbody></table>

### eslint-plugin-example（1.0.0 → 1.1.0）

暂无法确认这次升级会不会影响规则。

## 待确认事项和检查结果

- 是否升级 ESLint 并保持默认检查范围，还是同时开启三元循环条件检查？
- 保存后 lint 和测试均通过。
```
