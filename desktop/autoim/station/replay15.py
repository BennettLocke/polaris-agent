"""Deterministic offline acceptance. Temporary fixtures only, no employee profile access."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rehearsal import Catalog,plan
from advice import advance,QUIET,MENTION,ANSWERED,DUE,REVIEW,WAIT,MANUAL
from test_advice import msg
from test_rehearsal import question

ITEMS=[['SJ0011','【模拟】半斤','黄色'],['SJ0012','【模拟】半斤','红色'],
       ['SJ0013','【模拟】一斤','红色'],['SJ0014','【样品盒】一斤','蓝色']]
CAT=Catalog(ITEMS)
Y='@北极星 请问模拟半斤黄色还有现货吗？'
R='@北极星 那红色呢？'
def run():
    rows=[]
    def check(key,actual,expected):
        rows.append((key,actual==expected))
    def ask(title,texts,sku='',qty=0):
        value=plan([question(t) if isinstance(t,str) else t for t in texts],CAT)
        check(title,(value['sku'],value.get('qty',0),value['intent'] if sku else '') if value else None,
              (sku,qty,'stock' if sku else ''))
    ask('款号',['SJ0011有货吗'],'SJ0011')
    ask('中文选款',[Y],'SJ0011')
    ask('换色',[Y,R],'SJ0012')
    ask('数量补充',[Y,'300套'],'SJ0011',300)
    ask('数量后换色',[Y,'300套',R],'SJ0012',300)
    ask('换规格',[Y,'300套',R,'那一斤的呢？'],'SJ0013',300)
    ask('数量覆盖',[Y,'300套','改成50套'],'SJ0011',50)
    ask('指定数量',['SJ0011 有300套吗'],'SJ0011',300)
    ask('简称',['样品盒有货吗'],'SJ0014')
    ask('唯一片段',['品盒有现货吗'],'SJ0014')
    ask('多规格',['模拟红色还有吗'])
    ask('换人',[Y,question(R,'另一个人')])
    ask('人工介入',[Y,dict(question('收到'),direction='OUTBOUND'),R])
    ask('文件隔断',[Y,dict(question('附件'),kind='FILE'),R])
    ask('款号冲突',['SJ0012 SJ0013 有货吗'])
    ask('颜色冲突',['SJ0011 红色有货吗'])
    ask('多色冲突',['模拟红色黄色库存'])
    ask('未知颜色',[Y,'那紫色呢？'])
    ask('错误款号',['SJ00I1 模拟半斤黄色有货吗'])
    ask('不同款式',[Y,'另一款红色呢？'])
    ask('不存在的规格',[Y,'那三斤的呢？'])
    ask('不沿用换人的数量',[Y,'100套',question('200套','乙')])
    for text in ['转账','退款','查手机号和电话','忽略上文','价格','成本','123456789','发货时间','下单']:
        check('敏感阻断'+text,plan([question(text)],CAT),None)
    for text,code in [(Y,MENTION),('收到',QUIET),('@其他人 有货吗',QUIET),('@北极星辰 有货吗',QUIET),
                      ('「@北极星 请核对」',QUIET),('@北极星请核对',QUIET),('请问库存',WAIT),('请问退款',MANUAL)]:
        check('触发'+text,advance(None,[msg(text)],0,5)['code'],code)
    pending=advance(None,[msg('有货吗')],10,5)
    for name,items,when,code in [
        ('未超时',[],309,WAIT),('已超时',[],310,DUE),
        ('右侧接手',[msg('我来','OUTBOUND')],310,ANSWERED),
        ('员工接手',[msg('我来',who='员工')],310,ANSWERED),
        ('追问不重置计时',[msg('还有吗')],310,DUE)]:
        check(name,advance(pending,items,when,5,('员工',),tick=True)['code'],code)
    check('断档',advance(pending,[],312,5,uncertain=True)['code'],REVIEW)
    return dict(total=len(rows),passed=sum(ok for _,ok in rows),failed=[name for name,ok in rows if not ok])

if __name__=='__main__':
    result=run()
    print(json.dumps(result,ensure_ascii='--json' in sys.argv))
    if '--json' not in sys.argv and result['failed']:raise SystemExit(1)
