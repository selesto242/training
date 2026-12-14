"""トレーニングアプリの回帰テスト。

使い方:  python3 tests/run_tests.py
必要なもの: pip install playwright && playwright install chromium

時間のかかる処理（テンポ・休憩・カウントダウン）は、テスト用の複製で30倍速にして確認する。
GitHub への送信はブラウザ内で偽のAPIに差し替えるので、本物のリポジトリには何も書き込まない。
"""
import asyncio, base64, json, pathlib, sys, tempfile, time
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = (ROOT / 'index.html').read_text(encoding='utf-8')
TMP = pathlib.Path(tempfile.mkdtemp())
FAST = TMP / 'fast.html'
FAST.write_text(SRC.replace("paceTick()},d*1000)", "paceTick()},d*30)")
                   .replace("G.cdT=setInterval(tick,1000)", "G.cdT=setInterval(tick,30)")
                   .replace("G.rEnd=Date.now()+sec*1000", "G.rEnd=Date.now()+sec*30")
                   .replace("if(ls.get('tr-wuon',true)&&", "if(false&&"), encoding='utf-8')
NORMAL = TMP / 'normal.html'
NORMAL.write_text(SRC, encoding='utf-8')
URL_FAST, URL = FAST.as_uri(), NORMAL.as_uri()

results = []
def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('OK   ' if ok else 'FAIL ') + name + (f'  ({detail})' if detail and not ok else ''))

async def page(b, url, clear=True, store=None):
    ctx = await b.new_context(viewport={'width': 400, 'height': 860})
    await ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
    pg = await ctx.new_page(); pg.errs = []
    pg.on('pageerror', lambda e: pg.errs.append(str(e)))
    if store is not None:
        await pg.route('https://api.github.com/**', lambda r, q: fake_github(r, q, store))
    await pg.goto(url)
    if clear:
        # ブロックの開始週を今週に固定する（実行日によって休み週やテスト週に当たらないように）
        await pg.evaluate("()=>{localStorage.clear();const d=new Date();d.setDate(d.getDate()-((d.getDay()+6)%7));const p=n=>String(n).padStart(2,'0');localStorage.setItem('tr-b0',JSON.stringify(`${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())}`))}")
        await pg.reload(); await pg.wait_for_timeout(250)
    return pg

async def fake_github(route, req, store):
    h = {'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json'}
    path = req.url.split('/contents/')[1].split('?')[0]
    if req.method == 'GET':
        if path in store:
            return await route.fulfill(status=200, headers=h, body=json.dumps({'sha': store[path][1], 'content': base64.b64encode(store[path][0].encode()).decode()}))
        return await route.fulfill(status=404, headers=h, body='{}')
    if req.method == 'PUT':
        d = json.loads(req.post_data)
        if path in store and d.get('sha') != store[path][1]:
            return await route.fulfill(status=409, headers=h, body='{}')
        store[path] = (base64.b64decode(d['content']).decode(), 's%d' % (len(store) + int(time.time()*1000)))
        return await route.fulfill(status=201, headers=h, body='{}')
    await route.fulfill(status=200, headers={**h, 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': '*'})

async def draft(pg, k, ex):
    return await pg.evaluate(f"(JSON.parse(localStorage.getItem('tr-drafts'))||{{}}).{k}.ex.{ex}")

async def sessions(pg):
    return await pg.evaluate("JSON.parse(localStorage.getItem('tr-sessions')||'[]')")

async def t_guide_handsfree(b):
    pg = await page(b, URL_FAST)
    await pg.click('.tab[data-v=A]'); await pg.click('#gstart'); await pg.click('#gpace')
    await pg.wait_for_timeout(8000)
    d = await draft(pg, 'A', 'bss')
    check('ガイド：目標回数で自動停止して記録', d['done'][0] and d['reps'][0] == 8, str(d['reps']))
    check('ガイド：左右を別々に記録', d.get('lr') and d['lr'][0] == [8, 8], str(d.get('lr')))
    check('ガイド：休憩後に次のセットが自動で始まる', d['done'][1], str(d['done']))
    check('ガイド：エラーなし', not pg.errs, ';'.join(pg.errs))

async def t_skip_pause(b):
    pg = await page(b, URL_FAST)
    await pg.click('.tab[data-v=B]'); await pg.click('#gstart'); await pg.click('#gpace'); await pg.wait_for_timeout(900)
    await pg.click('#gnx')
    await pg.click('#gpace'); await pg.wait_for_timeout(300); await pg.click('#gfig')
    check('絵のタップで止まり、選択肢が出る', await pg.is_visible('#gstop'))
    await pg.click('#gsskip')
    d = await draft(pg, 'B', 'pu')
    check('飛ばしたセットは「済」にならない', d['done'][1:3] == [False, False] and d['skip'][1:3] == [True, True], f"{d['done']} {d.get('skip')}")
    await pg.click('#gx')
    ticks = await pg.eval_on_selector_all('.ex[data-id=pu] .tick', 'e=>e.map(x=>x.textContent)')
    check('カード一覧で「飛ばした」と表示', ticks[1] == '飛ばした', str(ticks))

async def t_rir_and_goal(b):
    pg = await page(b, URL_FAST)
    await pg.click('.tab[data-v=A]')            # 記録がない状態で、先に入力欄を作っておく
    check('記録がないときの目標は下限', await pg.input_value('#r-bss-0') == '8')
    await pg.fill('#r-rdl-0', '7')               # 1つだけ自分で書き換える
    t = int(time.time()*1000)
    prev = [{'id': str(t-9e8), 'date': '2026-01-10', 'day': 'A', 'ts': t-9e8, 'tot': 36,
             'ex': {'bss': {'reps': [9, 9, 9, 9], 'lv': 0, 'rir': '2'}, 'rdl': {'reps': [10, 10, 10], 'lv': 0, 'rir': '0'}}}]
    await pg.evaluate("s=>localStorage.setItem('tr-sessions',JSON.stringify(s))", prev); await pg.reload(); await pg.wait_for_timeout(250)
    await pg.click('.tab[data-v=A]')
    v = await pg.input_value('#r-bss-0')
    check('後から届いた記録で目標が更新される（余力2以上で＋2、久しぶりなので−2）', v == '9', v)
    check('自分で書き換えた欄は上書きしない', await pg.input_value('#r-rdl-0') == '7')
    check('触っていない欄は余力0なら据え置き（久しぶりの−2は下限で止まる）', await pg.input_value('#r-rdl-1') == '10')
    await pg.click('#gstart'); await pg.click('#gnx'); await pg.click('#gnx'); await pg.click('#gnx'); await pg.click('#gdone'); await pg.wait_for_timeout(200)
    check('最後のセットのあとに余力を聞く', await pg.is_visible('#grir'))
    await pg.click('[data-grir="3+"]')
    d = await draft(pg, 'A', 'bss')
    check('余力が記録される', d.get('rir') == '3+', str(d.get('rir')))

async def t_double_tap_and_edit(b):
    pg = await page(b, URL)
    await pg.click('.tab[data-v=B]'); await pg.click('.ex[data-id=pu] .tick'); await pg.click('#rskip')
    await pg.evaluate("()=>{const b=document.getElementById('done');b.click();b.click();b.click()}"); await pg.wait_for_timeout(400)
    check('完了の連打でも記録は1件', len(await sessions(pg)) == 1)
    await pg.click('#rlog'); await pg.click('.det'); await pg.fill('#eddate', '2026-01-02')
    inp = await pg.query_selector('.edit [data-ex=pu]'); await inp.fill('9'); await pg.click('#edsave')
    s = (await sessions(pg))[0]
    check('履歴の修正（日付・回数）', s['date'] == '2026-01-02' and s['ex']['pu']['reps'] == [9] and 'u' in s, json.dumps(s)[:120])

async def t_midnight(b):
    pg = await page(b, URL)
    await pg.click('.tab[data-v=A]'); await pg.click('.ex[data-id=bss] .tick'); await pg.click('#rskip')
    await pg.evaluate("()=>{const d=JSON.parse(localStorage.getItem('tr-drafts'));d.A.date='2000-01-01';d.A.lastEnd=Date.now()-20*36e5;localStorage.setItem('tr-drafts',JSON.stringify(d))}")
    await pg.reload(); await pg.wait_for_timeout(250); await pg.click('.tab[data-v=A]')
    ticks = await pg.eval_on_selector_all('.ex[data-id=bss] .tick', 'e=>e.map(x=>x.textContent)')
    check('日付が変わっても途中の記録は消えない', ticks[0] == '✓ 済', str(ticks))
    check('古い途中の記録には保存・続き・捨てるの案内', await pg.is_visible('#dkeep'))

async def t_two_devices(b):
    store = {}
    A = await page(b, URL, store=store); B = await page(b, URL, store=store)
    for p in (A, B):
        await p.evaluate("localStorage.setItem('tr-gh-tok',JSON.stringify('tok'))"); await p.reload(); await p.wait_for_timeout(1500)
    await A.click('.tab[data-v=A]'); await A.click('.ex[data-id=bss] .tick'); await A.click('#rskip'); await A.click('#done'); await A.wait_for_timeout(2500)
    await B.reload(); await B.wait_for_timeout(2000)
    check('別の端末に記録が引き継がれる', len(await sessions(B)) == 1)
    await B.click('.tab[data-v=B]'); await B.click('.ex[data-id=pu] .tick'); await B.click('#rskip'); await B.click('#done')
    await A.click('.tab[data-v=A]'); await A.click('.ex[data-id=rdl] .tick'); await A.click('#rskip'); await A.click('#done')
    await A.wait_for_timeout(3500); await A.reload(); await A.wait_for_timeout(2200); await B.reload(); await B.wait_for_timeout(2200)
    check('2台で同時に記録しても消えない', len(await sessions(A)) == 3 and len(await sessions(B)) == 3, f'{len(await sessions(A))} {len(await sessions(B))}')
    await B.click('.tab[data-v=log]'); d = await B.query_selector('.del'); await d.click(); await d.click(); await B.wait_for_timeout(2500)
    await A.reload(); await A.wait_for_timeout(2200)
    check('削除も引き継がれる', len(await sessions(A)) == 2)
    store['data.json'] = ('{broken', 'x1')
    await A.reload(); await A.wait_for_timeout(2200)
    check('送信先が読めないときは上書きしない', store['data.json'][0] == '{broken')
    check('同期：エラーなし', not A.errs and not B.errs, ';'.join(A.errs + B.errs))

async def t_circuit_and_chart(b):
    pg = await page(b, URL)
    t = int(time.time()*1000)
    s = [{'id': str(t-1), 'date': '2026-01-03', 'day': 'C', 'ts': t-1, 'rounds': 5, 'clv': 0, 'ex': {}},
         {'id': str(t-2), 'date': '2026-01-01', 'day': 'C', 'ts': t-2, 'rounds': 5, 'clv': 0, 'bp': [14, 12], 'ex': {}}]
    await pg.evaluate("s=>localStorage.setItem('tr-sessions',JSON.stringify(s))", s); await pg.reload(); await pg.wait_for_timeout(250)
    await pg.click('.tab[data-v=C]')
    check('サーキット：2回やり切るとレベルアップ可', await pg.is_visible('#cup'))
    await pg.click('#cup')
    check('サーキット：レベルで時間が変わる', (await pg.text_content('#cn')) == '0:45')
    await pg.click('#cgo'); await pg.wait_for_timeout(1200); await pg.reload(); await pg.wait_for_timeout(250); await pg.click('.tab[data-v=C]')
    check('サーキット：開き直しても続きから', (await pg.text_content('#cgo')) == '再開')
    await pg.click('.tab[data-v=log]')
    for m in ('vol', 'wt', 'bss', 'bp1', 'crd'):
        await pg.select_option('#gsel', m); await pg.wait_for_timeout(80)
    check('グラフ：全項目でエラーなし', not pg.errs, ';'.join(pg.errs))


async def t_new_b_menu(b):
    pg = await page(b, URL)
    await pg.click('.tab[data-v=B]')
    ids = await pg.eval_on_selector_all('.ex', 'e=>e.map(x=>x.dataset.id)')
    check('B の種目が入れ替わっている', ids[:4] == ['pu', 'row', 'rsa', 'sp'] and not set(ids) & {'dpu', 'inv', 'pike'}, str(ids))
    await pg.click('#gstart'); await pg.wait_for_timeout(200)
    for _ in range(8):
        if await pg.is_visible('#gwnext'): await pg.click('#gwnext')
    check('新しい種目のお手本が描ける', await pg.evaluate("document.querySelector('#gfig line')!==null"))
    check('新しい B：エラーなし', not pg.errs, ';'.join(pg.errs))

async def t_home_result_demo(b):
    pg = await page(b, URL)
    check('最初の画面はホーム', await pg.is_visible('.hnext'))
    nx = (await pg.text_content('.hnext h2'))[0]
    await pg.click('#hmenu'); await pg.click('.ex .demo'); await pg.wait_for_timeout(300)
    check('カードで動きのお手本が動く', await pg.evaluate("document.querySelector('.cfig line')!==null"))
    await pg.click('.ex .tick'); await pg.click('#rskip'); await pg.click('#done'); await pg.wait_for_timeout(300)
    check('完了後に結果画面が出る', await pg.is_visible('.res'))
    await pg.click('#rhome')
    check('ホームが記録済みになる', '記録済み' in await pg.text_content('.hnext .hk'))
    check('今週のリングが1回', (await pg.text_content('.ringtx b')) == '1')
    check('ホーム・結果：エラーなし', not pg.errs, ';'.join(pg.errs))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for t in (t_guide_handsfree, t_skip_pause, t_rir_and_goal, t_double_tap_and_edit, t_midnight, t_two_devices, t_circuit_and_chart, t_home_result_demo, t_new_b_menu):
            try:
                await t(b)
            except Exception as e:
                check(t.__name__ + ' が途中で失敗', False, repr(e)[:200])
        await b.close()
    bad = [r for r in results if not r[1]]
    print(f'\n{len(results) - len(bad)} / {len(results)} 件 OK')
    sys.exit(1 if bad else 0)

asyncio.run(main())
