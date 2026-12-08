import { parseMarkdown } from '../miniapp/src/utils/markdown.js'

const sample = `# 标题一 H1
## 标题二 H2
普通段落，包含 **加粗**、*斜体*、\`行内代码\` 和 [链接](https://example.com)。

> 这是引用
> 第二行

- 无序项一 **粗体**
  - 嵌套无序
  - 又一项
- 无序项二

1. 有序一
2. 有序二
   1. 嵌套有序

| 名字 | 说明 | 对齐 |
| --- | :---: | ---: |
| Alice | 工程师 | 右 |
| Bob | 设计师 | 右 |

\`\`\`python
def hello():
    return "world"
\`\`\`

---

结尾 ~~删除线~~ 测试。
`

const blocks = parseMarkdown(sample)
console.log(JSON.stringify(blocks, null, 1).slice(0, 1500))

const count = (pred) => blocks.filter(pred).length
const checks = []
checks.push(['heading h1', blocks.some(b => b.type==='heading' && b.level===1)])
checks.push(['heading h2', blocks.some(b => b.type==='heading' && b.level===2)])
checks.push(['paragraph w/ strong', blocks.some(b => b.type==='paragraph' && b.nodes.some(n => n.type==='strong'))])
checks.push(['paragraph w/ link', blocks.some(b => b.type==='paragraph' && b.nodes.some(n => n.type==='link'))])
checks.push(['blockquote', blocks.some(b => b.type==='blockquote')])
const lists = blocks.filter(b => b.type==='list')
checks.push(['two top lists', lists.length === 2])
const ul = lists.find(l => !l.ordered)
const ol = lists.find(l => l.ordered)
checks.push(['ul nested', ul && ul.items[0].children && ul.items[0].children.type==='list'])
checks.push(['ol nested', ol && ol.items[1].children && ol.items[1].children.type==='list'])
checks.push(['table', blocks.some(b => b.type==='table')])
const tbl = blocks.find(b => b.type==='table')
checks.push(['table headers=3', tbl && tbl.headers.length===3])
checks.push(['table rows=2', tbl && tbl.rows.length===2])
checks.push(['table aligns', tbl && JSON.stringify(tbl.aligns) === JSON.stringify(['','center','right'])])
checks.push(['code block', blocks.some(b => b.type==='code' && b.lang==='python')])
checks.push(['hr', blocks.some(b => b.type==='hr')])
checks.push(['del', blocks.some(b => b.type==='paragraph' && b.nodes.some(n => n.type==='del'))])

let ok = true
for (const [name, pass] of checks) { console.log((pass?'PASS':'FAIL')+' - '+name); if(!pass) ok=false }
console.log(ok ? '\nALL CHECKS PASSED' : '\nSOME CHECKS FAILED')
process.exit(ok?0:1)
