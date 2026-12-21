"""Standalone local report. No active content, tracking, network or real group details."""
from collections import Counter
from html import escape


def percent(n,d):
    return f'{n/d:.1%}' if d else '—'


def ratio(n,d):
    return f'{n} / {d}　{percent(n,d)}'


def e(value):
    return escape(str(value))


def table(head, rows):
    titles=''.join('<th>'+e(x)+'</th>' for x in head)
    data=''.join('<tr>'+''.join('<td>'+e(x)+'</td>' for x in row)+'</tr>' for row in rows)
    return '<div class="scroll"><table><thead><tr>'+titles+'</tr></thead><tbody>'+data+'</tbody></table></div>'


def verdict(pair):
    code,fact=pair
    labels=['静默','等待','提及','超时','人工接手','复核','回群确认','转人工']
    label=labels[code] if 0<=code<len(labels) else '未匹配'
    if fact:
        label+=' · '+(fact[1] or '追问款式')+(f' {fact[2]}{fact[3]}' if fact[2] else '')
    return label


STYLE="""*{box-sizing:border-box}body{margin:0;background:#f2f6f7;color:#143444;font:15px/1.65
'Microsoft YaHei UI',sans-serif}main{margin:32px auto;padding:0 18px;max-width:1150px}
header,section{background:white;border:1px solid #dde6e7;border-radius:12px;padding:22px 26px;
margin:16px 0}header{background:#123445;color:#effafa}header small{color:#9ae7cf;letter-spacing:1px}
h1{font-size:26px;margin:8px 0}h2{font-size:18px;margin:0 0 10px}p{margin:6px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:10px}
.tile{background:#ecf6f3;border-radius:9px;padding:12px 16px;color:#145955}
b{display:block;font-size:23px;font-weight:600;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:9px 10px;
border-bottom:1px solid #e0e8e9;min-width:65px}th{background:#eef4f6;color:#385560}
.scroll{overflow:auto;margin:14px 0}summary{cursor:pointer;color:#057970}
.note{color:#536d76;font-size:14px}.warn{color:#994700;background:#fff5dc;padding:10px 14px}
@media print{body,header{background:white;color:black}section{break-inside:avoid}main{margin:0}}"""


def render(s,rows):
    b,h,m=s['bench'],s['health'],s['models']
    d=h['delta']
    def tiles(*values):
        return '<div class="tiles">'+''.join(f'<div class="tile">{e(k)}<b>{e(v)}</b></div>' for k,v in values)+'</div>'
    def part(label,body):
        return '<section><h2>'+e(label)+'</h2>'+body+'</section>'
    out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>北极星 · 内部测试报告</title><style>'+STYLE+'</style><main>']
    out.append(f'<header><small>北极星　/　v0.15.1　　 {e(s["phase"])}</small><h1>企业微信只读观察 · 内部测试报告</h1>'
               f'<p>开始于 {e(s["start"])}　　更新于 {e(s["now"])}　　北京时间</p>'
               '<p>使用模拟问题和合成画面，未向群聊投递测试消息。实机观察只统计运行状态。</p></header>')
    if s['running']:
        out.append(f'<p>预计最迟 {e(s["deadline"])} 收尾。刷新本页可读取已保存的结果。若更新时间超过两分钟，请检查调试中心。</p>')
    if s['errors'] or (not s['running'] and b['n']!=500):
        out.append('<p class="warn">部分测试未完成。'+e('，'.join(s['errors']))+'</p>')
    out.append(part('01　模拟消息　'+str(b['n'])+' / 500',
        tiles(('规则判断通过',ratio(b['rule_pass'],b['rules'])),('画面判断通过',ratio(b['ocr_pass'],b['ocr'])),
              ('气泡正文一致',ratio(b['exact'],b['ocr'])),('两组综合通过',ratio(b['passed'],b['n'])))+
        '<p class="note">每条消息只计一次。规则测试给定上文，核对是否触发、款号和数量单位。40 张合成聊天画面共 200 个气泡，独立核对收发方向、触发及选款。综合值仅适用于本套固定样本，不能推算真实客服回答准确率。</p>'+
        table(('指标','结果','口径'),[
            ('气泡检出',ratio(b['detected'],b['ocr']),f'按位置一对一匹配，额外检出 {b["extras"]} 条'),
            ('字符错误率',ratio(b['errors'],b['chars']),'统一全半角、忽略空白后计算编辑距离，含漏检'),
            ('收发方向',ratio(b['direction'],b['ocr']),'缺失按失败计'),
            ('来信昵称',ratio(b['named'],b['names']),'只比较左侧模拟发言人'),
            ('提及命中',ratio(b['hit'],b['at']),f'另有 {b["false_at"]} 条非提及被误触发'),
            ('独立档案与去重',ratio(sum(s['checks'].values()),len(s['checks'])),
             '额外检查，不计入 500 条。'+('，'.join(k for k,v in s['checks'].items() if not v) or '同文连发、跨群、重看、滚动和重启'))
        ])))
    bad=[x for x in rows if not x['passed'] or x.get('exact') is False or x.get('sender') is False or x.get('extras')]
    grouped=Counter(x['tag'] for x in bad)
    out.append(part('02　失败或待核对样本　'+str(len(bad)),
        '<p>'+e('　'.join(f'{k} {v} 条' for k,v in grouped.items()) or '当前没有待核对项')+'</p>'+
        (table(('编号','模拟原文','识别结果','预期','实际','附加信息'),[
            (x['id'],x['text'],x.get('received','文字输入'),verdict(x['want']),verdict(x['got']),
             (str(x['font'])+' px · '+x['method']+(' · 昵称不符' if x['sender'] is False else '') if 'font' in x else x['tag']))
            for x in bad]) if bad else '')+
        '<details><summary>按场景看通过率</summary>'+table(('输入','场景','通过'),[
            (label,tag,ratio(sum(x['passed'] for x in subset if x['tag']==tag),n))
            for prefix,label in [('T','文字'),('V','画面')]
            for subset in [[x for x in rows if x['id'][0]==prefix]]
            for tag,n in Counter(x['tag'] for x in subset).items()])+'</details>'))
    if s['mode']=='night':
        stock=dict(available='有可用量',zero='零库存',short='不足',enough='满足',unknown='待核实',unit='单位不符')
        source=dict(mimo='MiMo',guard='复核话术',fallback='备用话术')
        done=[x for x in m if 'source' in x]
        out.append(part('03　模拟提问，实查 ERP 与 MiMo',
            tiles(('抽测进度',f'{len(m)} / {s["budget"]}'),('返回建议',len(done)),
                  ('来源为 MiMo',sum(x['source']=='mimo' for x in done)),('用语符合库存结论',ratio(sum(x['passed'] for x in done),len(done))))+
            '<p class="note">每 18 分钟抽一组，最多 24 组。按当时库存核对款号、需求量和建议措辞，未独立盘点实物。切换至备用话术或未返回的样本分别列出。抽测不计入 500 条。</p>'+
            table(('时间','预期选款','库存','来源','耗时','建议或状态'),[
                (x['at'][11:],(x['want'][1]+(' '+str(x['want'][2])+x['want'][3] if x['want'][2] else '')) if 'want' in x else '—',
                 stock.get(x.get('stock'),'—'),source.get(x.get('source'),'—'),
                 f'{x["ms"]/1000:.1f} 秒' if 'ms' in x else '—',
                 ('' if x['passed'] else '待核对 · ')+x.get('draft',x.get('error','跳过本轮')))
                for x in m])))
        out.append(part('04　B 工位真实运行状态',
            tiles(('观察在线采样',ratio(h['online'],h['samples'])),('轮询开启采样',h['polling']),
                  ('读取循环增量',d.get('loops',0)),('内存采样峰值',str(h['peak'])+' MB'))+
            table(('项目','本轮记录'),[
                ('三群有新观察记录的次数','　'.join(f'{g} 群 {h["visits"].get(str(g),0)}' for g in (1,2,3))),
                ('读取异常 / 卡顿 / 未衔接增量',' / '.join(str(d.get(k,0)) for k in ('failed','stalls','gaps'))),
                ('新增消息计数 / 重载 / 计数复位',f'{d.get("added",0)} / {d.get("reloads",0)} / {h["restarts"]}'),
                ('连接失败采样 / 最长采样间隔',f'{h["issues"]} 次 / {h["maxInterval"]} 秒'),
                ('状态提示采样','，'.join(f'{k} {v}' for k,v in h['warnings'].items()) or '无')])+
            '<p class="note">约每 30 秒以 SSH 读取 B 数字状态。在线要求心跳新鲜、观察中且读取进程工作。无新消息时无法计算真实漏读率。未衔接段数不等于漏读数，采样之间发生的短暂变化可能无法捕获。</p>'))
    return ''.join(out)+'</main></html>'
