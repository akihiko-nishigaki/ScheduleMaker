import base64, json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "ScheduleMaker.html").as_uri()
SAMPLE = ROOT / "samples" / "sample.json"
EXP = {"2026-01-01","2026-01-12","2026-02-11","2026-02-23","2026-03-20","2026-04-29","2026-05-03",
"2026-05-04","2026-05-05","2026-05-06","2026-07-20","2026-08-11","2026-09-21","2026-09-22","2026-09-23",
"2026-10-12","2026-11-03","2026-11-23"}
fails = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name, info if not cond else "")
    if not cond: fails.append(name)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1500,"height":900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(HTML)
    hol = pg.evaluate("Object.keys(SM.holidaysForYear(2026)).sort()")
    check("holidays 2026 match", set(hol) == EXP, (set(hol) ^ EXP))
    # other years sanity
    check("2027 spring equinox 3/21", pg.evaluate("SM.holidayName('2027-03-21')") == "春分の日")
    check("2024 振替 2/12", pg.evaluate("SM.holidayName('2024-02-12')") == "振替休日")
    check("2019 国民の休日 4/30", pg.evaluate("SM.holidayName('2019-04-30')") == "国民の休日")
    check("2020 海の日 7/23", pg.evaluate("SM.holidayName('2020-07-23')") == "海の日")
    # date parse no UTC shift
    check("parseDate local", pg.evaluate("SM.fmtDate(SM.parseDate('2026-12-01'))") == "2026-12-01")
    check("parseDate invalid", pg.evaluate("SM.parseDate('2026-02-30')") is None)
    # load sample via file input
    pg.set_input_files("#fileLoad", str(SAMPLE))
    pg.wait_for_timeout(500)
    msg = pg.inner_text("#msg")
    check("sample loaded", "読み込みました" in msg, msg)
    check("5 tasks", pg.evaluate("SM.getState().tasks.length") == 5)
    pg.screenshot(path=str(ROOT/"tests"/"shot_form_label.png"))
    check("label input wide", pg.evaluate("Math.min(...[...document.querySelectorAll('#editor .prow .lbl')].map(e=>e.getBoundingClientRect().width))") > 150)
    for tab, name in (("calendar","preview_calendar.png"),("gantt","preview_gantt.png")):
        pg.evaluate(f"SM.setTab('{tab}')")
        pg.wait_for_timeout(300)
        data = pg.evaluate("document.querySelector('#stage canvas').toDataURL('image/png')")
        (ROOT/"samples"/name).write_bytes(base64.b64decode(data.split(",")[1]))
    # validation errors
    bad = pg.evaluate("""[
      SM.validateSchedule({format:'x',version:1,tasks:[]}).errors.length,
      SM.validateSchedule({format:'schedule-maker',version:1,tasks:[{name:'a',color:'#fff',periods:[{from:'2026-12-05',to:'2026-12-01'}]}]}).errors,
      SM.validateSchedule({format:'schedule-maker',version:1,tasks:[{name:'a',color:'#fff',periods:[{from:'2026/12/05',to:'2026-12-06'}]}]}).errors]""")
    check("validate format err", bad[0] >= 1)
    check("validate from>to", any("開始日が終了日より後" in e for e in bad[1]), bad[1])
    check("validate date fmt", any("YYYY-MM-DD" in e for e in bad[2]), bad[2])
    # invalid file shows error
    pg.evaluate("SM.loadJsonText('{\"format\":\"nope\"}')")
    check("error message shown", "問題があります" in pg.inner_text("#msg"))
    # shift
    r = pg.evaluate("""(()=>{const v=SM.validateSchedule(SM.builtinTemplate().data).data;
      const s=SM.shiftSchedule(v,'2027-06-01'); return [s.tasks[0].periods[0].from, s.milestones[3].date, v.tasks[0].periods[0].from]})()""")
    check("shift start", r[0] == "2027-06-01" and r[1] == "2027-09-20" and r[2] == "2026-04-01", r)
    # template UI apply
    pg.evaluate("SM.setState(SM.defaultData())")
    pg.click("#btnTpl"); pg.fill('#dlg .tpl input[type=date]', "2027-01-04")
    pg.once("dialog", lambda d: d.accept())
    pg.click("#dlg .tpl button.primary")
    pg.wait_for_timeout(300)
    check("template applied", pg.evaluate("SM.getState().tasks[0].periods[0].from") == "2027-01-04")
    # autosave restore
    pg.reload(); pg.wait_for_timeout(300)
    check("autosave restore", pg.evaluate("SM.getState().tasks.length") == 5)
    # default view with long range gantt
    check("no console errors", not errs, errs)
    # separate month render
    n = pg.evaluate("SM.renderCalendar(SM.getState(),{only:SM.calendarMonths(SM.getState())[0]}).canvas.height")
    check("separate month canvas", n > 100)
    # ---- monthly gantt ----
    mp = pg.evaluate("""(()=>{const f=(s,m)=>SM.monthPos(2026,12,SM.parseDate(s),m);
      return [f('2026-12-01','start'), f('2026-12-16','start'), f('2026-12-31','end'), f('2027-01-16','start'), f('2027-02-28','end'), f('2026-12-16','mid')]})()""")
    check("monthPos", abs(mp[0]-0)<1e-9 and abs(mp[1]-15/31)<1e-9 and abs(mp[2]-1)<1e-9 and abs(mp[3]-(1+15/31))<1e-9 and abs(mp[4]-3)<1e-9 and abs(mp[5]-15.5/31)<1e-9, mp)
    old = pg.evaluate("SM.validateSchedule({format:'schedule-maker',version:1,tasks:[],settings:{dayWidth:20}}).data.settings")
    check("old json defaults", old["ganttScale"] == "day" and old["monthWidth"] == 80, old)
    badm = pg.evaluate("SM.validateSchedule({format:'schedule-maker',version:1,tasks:[],settings:{ganttScale:'year',monthWidth:5}}).errors.length")
    check("month settings validation", badm == 2, badm)
    errs.clear()
    pg.set_input_files("#fileLoad", str(SAMPLE)); pg.wait_for_timeout(400)
    pg.evaluate("(()=>{const s=SM.getState(); s.settings.ganttScale='month'; SM.setState(s)})()")
    pg.evaluate("SM.setTab('gantt')"); pg.wait_for_timeout(300)
    data = pg.evaluate("document.querySelector('#stage canvas').toDataURL('image/png')")
    (ROOT/"samples"/"preview_gantt_month.png").write_bytes(base64.b64decode(data.split(",")[1]))
    check("month render ok", pg.evaluate("SM.renderGantt(SM.getState()).canvas.width") > 300)
    pg.evaluate("(()=>{const s=SM.getState(); s.settings.monthWidth=40; s.settings.ganttRange={from:'2026-05-10',to:'2026-09-03'}; SM.setState(s)})()")
    pg.wait_for_timeout(200)
    check("month manual range", pg.evaluate("SM.renderGantt(SM.getState()).canvas.width") > 300)
    check("month png blob", pg.evaluate("new Promise(r=>SM.renderGantt(SM.getState()).canvas.toBlob(b=>r(b&&b.size>1000),'image/png'))"))
    check("saved json keeps month", pg.evaluate("JSON.parse(JSON.stringify(SM.getState())).settings.ganttScale") == "month")
    check("no console errors (month)", not errs, errs)
    # ---- title never truncated: canvas wide enough for full title ----
    tw = pg.evaluate("""(()=>{const s=SM.getState(); s.settings.monthWidth=80; s.settings.ganttRange=null; s.title='サンプル業務システム開発';
      const c=document.createElement('canvas').getContext('2d'); c.font='bold 26px sans-serif';
      const r=SM.renderGantt(s).canvas; return [r.__logicalW, c.measureText(s.title).width]})()""")
    check("month title fits", tw[0] >= tw[1] + 48, tw)
    s2 = pg.evaluate("""(()=>{const s=SM.getState(); s.title='あ'.repeat(100); s.settings.ganttScale='day';
      return [SM.renderGantt(s).canvas.__logicalW, SM.renderCalendar(s).canvas.__logicalW, 100*10+48]})()""")
    check("long title widens day gantt/calendar", s2[0] >= s2[2] and s2[1] >= s2[2], s2)
    # ---- weekly gantt ----
    errs.clear()
    wp = pg.evaluate("""(()=>{const b=SM.parseDate('2026-12-06'); const f=(s,m)=>SM.weekPos(b,SM.parseDate(s),m);
      return [f('2026-12-06','start'), f('2026-12-09','start'), f('2026-12-12','end'), f('2026-12-13','start'), f('2026-12-09','mid'), f('2026-11-29','start'),
              SM.fmtDate(SM.weekStart(SM.parseDate('2026-12-09'))), SM.fmtDate(SM.weekStart(SM.parseDate('2026-12-06'))), SM.fmtDate(SM.weekStart(SM.parseDate('2026-12-12')))]})()""")
    check("weekPos", abs(wp[0])<1e-9 and abs(wp[1]-3/7)<1e-9 and abs(wp[2]-1)<1e-9 and abs(wp[3]-1)<1e-9 and abs(wp[4]-3.5/7)<1e-9 and abs(wp[5]+1)<1e-9, wp)
    check("weekStart sunday", wp[6]=="2026-12-06" and wp[7]=="2026-12-06" and wp[8]=="2026-12-06", wp[6:])
    oldw = pg.evaluate("SM.validateSchedule({format:'schedule-maker',version:1,tasks:[],settings:{dayWidth:20}}).data.settings")
    check("old json weekWidth default", oldw["weekWidth"] == 56 and oldw["ganttScale"] == "day", oldw)
    okw = pg.evaluate("SM.validateSchedule({format:'schedule-maker',version:1,tasks:[],settings:{ganttScale:'week',weekWidth:70}})")
    check("week json accepted", okw["ok"] and okw["data"]["settings"]["ganttScale"] == "week" and okw["data"]["settings"]["weekWidth"] == 70, okw)
    badw = pg.evaluate("SM.validateSchedule({format:'schedule-maker',version:1,tasks:[],settings:{weekWidth:10}}).errors.length")
    check("weekWidth validation", badw == 1, badw)
    # range rounding: from Wed 2026-12-09 to Tue 2026-12-15 -> Sun 12/6 .. Sat 12/19 = 2 weeks
    rw = pg.evaluate("""(()=>{const s=SM.defaultData(); s.title='t'; s.settings.ganttScale='week'; s.settings.weekWidth=60; s.settings.showToday=false;
      s.tasks.push({id:'a',name:'x',color:'#4F7DF3',note:'',periods:[{from:'2026-12-09',to:'2026-12-15',label:''}]});
      const w=SM.renderGantt(s).canvas.__logicalW; s.settings.ganttRange={from:'2026-12-09',to:'2026-12-16'}; const w2=SM.renderGantt(s).canvas.__logicalW;
      s.settings.ganttRange={from:'2026-12-06',to:'2026-12-12'}; const w3=SM.renderGantt(s).canvas.__logicalW; return [w,w2,w3]})()""")
    check("week range rounding", rw[0] - rw[2] == 60 and rw[1] == rw[0], rw)
    # save/load round trip through UI state
    pg.set_input_files("#fileLoad", str(SAMPLE)); pg.wait_for_timeout(400)
    pg.evaluate("SM.setTab('gantt')"); pg.wait_for_timeout(200)
    check("toggle visible on gantt", pg.is_visible("#ganttBar"))
    pg.click('#ganttSeg button[data-scale="week"]'); pg.wait_for_timeout(300)
    check("toggle -> week", pg.evaluate("SM.getState().settings.ganttScale") == "week")
    check("editor select synced (week)", pg.input_value("#selGanttScale") == "week")
    check("bar shows week label", "1週" in pg.inner_text("#gbName") and pg.evaluate("document.querySelector('#gbW').value") == "56")
    check("segment on", pg.evaluate("document.querySelector('#ganttSeg button.on').dataset.scale") == "week")
    pg.fill("#gbW", "90"); pg.wait_for_timeout(300)
    check("bar width -> weekWidth", pg.evaluate("SM.getState().settings.weekWidth") == 90)
    check("editor shows 90", pg.evaluate("[...document.querySelectorAll('#editor input[type=number]')].some(i=>i.value==='90')"))
    pg.fill("#gbW", "56"); pg.wait_for_timeout(200)
    data = pg.evaluate("document.querySelector('#stage canvas').toDataURL('image/png')")
    (ROOT/"samples"/"preview_gantt_week.png").write_bytes(base64.b64decode(data.split(",")[1]))
    check("week json roundtrip", pg.evaluate("(()=>{const o=JSON.parse(JSON.stringify(SM.getState())); const v=SM.validateSchedule(o); return v.ok && v.data.settings.ganttScale==='week' && v.data.settings.weekWidth===56})()"))
    pg.select_option("#selGanttScale", "month"); pg.wait_for_timeout(300)
    check("select -> month synced to bar", pg.evaluate("SM.getState().settings.ganttScale") == "month" and pg.evaluate("document.querySelector('#ganttSeg button.on').dataset.scale") == "month")
    check("bar month width", pg.evaluate("document.querySelector('#gbW').value") == "80")
    pg.click('#ganttSeg button[data-scale="day"]'); pg.wait_for_timeout(300)
    check("toggle -> day", pg.input_value("#selGanttScale") == "day" and pg.evaluate("document.querySelector('#gbW').value") == "24")
    pg.evaluate("SM.setTab('calendar')"); pg.wait_for_timeout(200)
    check("toggle hidden on calendar", not pg.is_visible("#ganttBar"))
    check("no console errors (week)", not errs, errs)
    # =================== プレビュー上の直接編集 ===================
    import calendar as _cal, datetime as _dt
    errs.clear()
    # --- 座標→日付（純粋関数） ---
    xd = pg.evaluate("""(()=>{const f=(x,g)=>SM.fmtDate(SM.xToDate(x,g));
      const day={unit:'day',x0:100,w:24,base:SM.parseDate('2026-12-01')};
      const wk={unit:'week',x0:100,w:56,base:SM.parseDate('2026-12-06')};
      const mo={unit:'month',x0:100,w:80,baseY:2026,baseM:12};
      return [f(100,day),f(123.9,day),f(124,day),f(100+24*10+5,day),f(99,day),
              f(100,wk),f(107.9,wk),f(108,wk),f(100+17,wk),f(100+56,wk),f(100+55.9,wk),
              f(100,mo),f(140,mo),f(100+80*15/31,mo),f(179.9,mo),f(180,mo),f(100+80+80*27/28,mo),f(100+160+1,mo)]})()""")
    exp = ["2026-12-01","2026-12-01","2026-12-02","2026-12-11","2026-11-30",
           "2026-12-06","2026-12-06","2026-12-07","2026-12-08","2026-12-13","2026-12-12",
           "2026-12-01","2026-12-16","2026-12-16","2026-12-31","2027-01-01","2027-01-30","2027-02-01"]
    check("xToDate day/week/month", xd == exp, [(a, b) for a, b in zip(xd, exp) if a != b])

    def fx(scale="day"):
        rg = {"day": ("2026-12-01","2026-12-31"), "week": ("2026-12-01","2026-12-31"), "month": ("2026-11-01","2027-02-28")}[scale]
        return {"format":"schedule-maker","version":1,"title":"直接編集テスト","tasks":[
          {"id":"a","name":"設計","color":"#4F7DF3","note":"","periods":[{"from":"2026-12-02","to":"2026-12-04","label":""}]},
          {"id":"b","name":"製造","color":"#16A34A","note":"","periods":[{"from":"2026-12-07","to":"2026-12-10","label":"実装"}]}],
          "milestones":[{"id":"m1","name":"中間","date":"2026-12-20","color":"#E5484D"}],"holidays":[],
          "settings":{"calendarRange":{"from":"2026-12-01","to":"2026-12-31"},"ganttRange":{"from":rg[0],"to":rg[1]},
                      "dayWidth":24,"showToday":False,"scale":2,"ganttScale":scale,"monthWidth":80,"weekWidth":56}}
    def load(d, tabname):
        pg.evaluate("d=>SM.setState(SM.validateSchedule(d).data)", d)
        pg.evaluate(f"SM.setTab('{tabname}')"); pg.wait_for_timeout(250)
    def LAY(): return pg.evaluate("SM.layoutInfo()")
    def ST(): return pg.evaluate("JSON.parse(JSON.stringify(SM.getState()))")
    def D(s): return _dt.date.fromisoformat(s)
    def xof(L, s):
        g = L["geo"]; d = D(s)
        if g["unit"] == "day": return g["x0"] + ((d - D(g["base"])).days + .5) * g["w"]
        if g["unit"] == "week": return g["x0"] + ((d - D(g["base"])).days + .5) / 7 * g["w"]
        idx = (d.year - g["baseY"]) * 12 + (d.month - g["baseM"]); dim = _cal.monthrange(d.year, d.month)[1]
        return g["x0"] + (idx + (d.day - .5) / dim) * g["w"]
    def rowy(L, ti): return L["rowsTop"] + ti * L["rowH"] + L["rowH"] / 2
    def C(x, y): return pg.evaluate("([x,y])=>SM.clientOf(x,y)", [x, y])
    def mdrag(x1, y1, x2, y2, hold=False):
        a, b = C(x1, y1), C(x2, y2)
        pg.mouse.move(a["x"], a["y"]); pg.mouse.down()
        pg.mouse.move((a["x"]+b["x"])/2, (a["y"]+b["y"])/2, steps=4); pg.mouse.move(b["x"], b["y"], steps=6)
        if not hold: pg.mouse.up(); pg.wait_for_timeout(250)
    def rclick(x, y):
        c = C(x, y); pg.mouse.click(c["x"], c["y"], button="right"); pg.wait_for_timeout(150)
    def menu_items(): return pg.evaluate("[...document.querySelectorAll('.ctxmenu button.cmi')].map(b=>b.textContent)")
    def periods(ti): return [(p["from"], p["to"]) for p in ST()["tasks"][ti]["periods"]]
    def bar(L, ti): return [b for b in L["bars"] if b["ti"] == ti][0]

    for scale in ("day", "week", "month"):
        load(fx(scale), "gantt"); L = LAY()
        # 1. 空き行ドラッグで期間追加（日付は日単位にスナップ）
        mdrag(xof(L, "2026-12-14"), rowy(L, 0), xof(L, "2026-12-18"), rowy(L, 0))
        check(f"[{scale}] drag empty row -> add period", ("2026-12-14", "2026-12-18") in periods(0) and len(periods(0)) == 2, periods(0))
    # --- 日次で詳細 ---
    load(fx("day"), "gantt"); L = LAY(); b0 = bar(L, 0)
    # 2. バー中央ドラッグで移動（日数維持）
    mdrag(xof(L, "2026-12-03"), b0["y"] + b0["h"]/2, xof(L, "2026-12-06"), b0["y"] + b0["h"]/2)
    check("move bar keeps length", periods(0) == [("2026-12-05", "2026-12-07")], periods(0))
    # 7. Ctrl+Z / Ctrl+Y
    pg.keyboard.press("Control+z"); pg.wait_for_timeout(250)
    check("Ctrl+Z undo move", periods(0) == [("2026-12-02", "2026-12-04")], periods(0))
    pg.keyboard.press("Control+y"); pg.wait_for_timeout(250)
    check("Ctrl+Y redo move", periods(0) == [("2026-12-05", "2026-12-07")], periods(0))
    pg.keyboard.press("Control+z"); pg.wait_for_timeout(250)
    # 3. 右端伸縮・左端伸縮
    L = LAY(); b0 = bar(L, 0)
    mdrag(b0["x"] + b0["w"] - 2, b0["y"] + b0["h"]/2, xof(L, "2026-12-08"), b0["y"] + b0["h"]/2)
    check("resize right edge", periods(0) == [("2026-12-02", "2026-12-08")], periods(0))
    L = LAY(); b0 = bar(L, 0)
    mdrag(b0["x"] + 2, b0["y"] + b0["h"]/2, xof(L, "2026-12-01"), b0["y"] + b0["h"]/2)
    check("resize left edge", periods(0) == [("2026-12-01", "2026-12-08")], periods(0))
    L = LAY(); b0 = bar(L, 0)
    mdrag(b0["x"] + b0["w"] - 2, b0["y"] + b0["h"]/2, b0["x"] - 10, b0["y"] + b0["h"]/2)
    pf, pt = periods(0)[0]
    check("resize keeps from<=to", pf <= pt, periods(0))
    # カーソル
    L = LAY(); b1 = bar(L, 1)
    def cur(x, y):
        c = C(x, y); pg.mouse.move(c["x"], c["y"]); pg.wait_for_timeout(60)
        return pg.evaluate("document.getElementById('ovl').style.cursor")
    got = (cur(b1["x"] + b1["w"]/2, b1["y"] + 5), cur(b1["x"] + b1["w"] - 2, b1["y"] + 5), cur(xof(L, "2026-12-28"), rowy(L, 1)))
    check("cursor move/resize/crosshair", got == ("move", "ew-resize", "crosshair"), got)
    # 4. 右クリック -> マイルストーン追加（自前ダイアログ）
    load(fx("day"), "gantt"); L = LAY()
    rclick(xof(L, "2026-12-15"), rowy(L, 1))
    items = menu_items()
    check("ctx menu empty -> milestone", items == ["この日にマイルストーンを追加"], items)
    pg.screenshot(path=str(ROOT/"tests"/"shot_context_menu_empty.png"))
    pg.click(".ctxmenu button.cmi"); pg.wait_for_timeout(100)
    pg.fill("#popInput", "レビュー会"); pg.click("#popOk"); pg.wait_for_timeout(250)
    ms = ST()["milestones"]
    check("ctx add milestone", any(m["name"] == "レビュー会" and m["date"] == "2026-12-15" for m in ms), ms)
    # バー右クリック -> メニュー3項目、ラベル編集・削除
    L = LAY(); b1 = bar(L, 1)
    rclick(b1["x"] + b1["w"]/2, b1["y"] + b1["h"]/2)
    items = menu_items()
    check("ctx menu bar", items == ["ラベル編集", "この期間を削除", "この日にマイルストーンを追加"], items)
    pg.screenshot(path=str(ROOT/"tests"/"shot_context_menu.png"))
    pg.click(".ctxmenu button.cmi >> text=ラベル編集"); pg.fill("#popInput", "結合"); pg.click("#popOk"); pg.wait_for_timeout(200)
    check("edit label", ST()["tasks"][1]["periods"][0]["label"] == "結合")
    L = LAY(); b1 = bar(L, 1)
    rclick(b1["x"] + b1["w"]/2, b1["y"] + b1["h"]/2)
    pg.click(".ctxmenu button.cmi >> text=この期間を削除"); pg.wait_for_timeout(250)
    check("delete period via ctx", periods(1) == [], periods(1))
    # 5. マイルストーンドラッグ
    load(fx("day"), "gantt"); L = LAY(); m = L["ms"][0]
    mdrag(m["cx"], m["cy"], xof(L, "2026-12-25"), m["cy"])
    check("drag milestone", ST()["milestones"][0]["date"] == "2026-12-25", ST()["milestones"])
    L = LAY(); m = L["ms"][0]; rclick(m["cx"], m["cy"])
    items = menu_items()
    check("ctx menu milestone", items == ["名前を変更", "削除"], items)
    pg.click(".ctxmenu button.cmi >> text=名前を変更"); pg.fill("#popInput", "改名"); pg.click("#popOk"); pg.wait_for_timeout(200)
    check("rename milestone", ST()["milestones"][0]["name"] == "改名")
    L = LAY(); m = L["ms"][0]; rclick(m["cx"], m["cy"])
    pg.click(".ctxmenu button.cmi >> text=削除"); pg.wait_for_timeout(250)
    check("delete milestone", ST()["milestones"] == [])
    # ドラッグ中プレビューのスクリーンショット
    load(fx("day"), "gantt"); L = LAY()
    mdrag(xof(L, "2026-12-14"), rowy(L, 0), xof(L, "2026-12-19"), rowy(L, 0), hold=True)
    pg.screenshot(path=str(ROOT/"tests"/"shot_drag_preview.png"))
    pg.mouse.up(); pg.wait_for_timeout(200)
    # PNG出力にオーバーレイが混ざらない（プレビューのcanvasと出力用レンダリングが同一）
    same = pg.evaluate("""(()=>{const a=document.querySelector('#stage canvas').toDataURL();
      const b=SM.renderGantt(SM.getState()).canvas.toDataURL(); return a===b})()""")
    check("preview canvas == export render (no overlay)", same)
    # 6. カレンダー: ドラッグ -> 工程選択 -> 追加
    load(fx("day"), "calendar"); L = LAY()
    cell = {c["date"]: c for c in L["cells"]}
    def cc(s): c = cell[s]; return c["x"] + c["w"]/2, c["y"] + c["h"] - 8
    x1, y1 = cc("2026-12-09"); x2, y2 = cc("2026-12-11")
    mdrag(x1, y1, x2, y2, hold=True); pg.screenshot(path=str(ROOT/"tests"/"shot_calendar_drag.png")); pg.mouse.up(); pg.wait_for_timeout(250)
    picks = pg.evaluate("[...document.querySelectorAll('.popbox button.pick')].map(b=>b.textContent)")
    check("calendar picker lists tasks", picks == ["設計", "製造"], picks)
    pg.screenshot(path=str(ROOT/"tests"/"shot_calendar_picker.png"))
    pg.click(".popbox button.pick >> text=製造"); pg.wait_for_timeout(250)
    check("calendar add to existing task", ("2026-12-09", "2026-12-11") in periods(1), periods(1))
    L = LAY(); cell = {c["date"]: c for c in L["cells"]}
    x1, y1 = cc("2026-12-16"); x2, y2 = cc("2026-12-23")   # 週をまたぐ
    mdrag(x1, y1, x2, y2); pg.wait_for_timeout(100)
    pg.fill("#popInput", "新工程X"); pg.click("#popOk"); pg.wait_for_timeout(250)
    st = ST()
    check("calendar new task multi-week", st["tasks"][-1]["name"] == "新工程X" and st["tasks"][-1]["periods"] == [{"from": "2026-12-16", "to": "2026-12-23", "label": ""}], st["tasks"][-1])
    # カレンダー右クリック
    L = LAY(); cell = {c["date"]: c for c in L["cells"]}
    x, y = cc("2026-12-28"); rclick(x, y)
    items = menu_items()
    check("calendar ctx cell", items == ["この日にマイルストーンを追加"], items)
    pg.click(".ctxmenu button.cmi"); pg.fill("#popInput", "締切"); pg.click("#popOk"); pg.wait_for_timeout(250)
    check("calendar add milestone", any(m["name"] == "締切" and m["date"] == "2026-12-28" for m in ST()["milestones"]))
    L = LAY(); bb = bar(L, 1)
    rclick(bb["x"] + bb["w"]/2, bb["y"] + bb["h"]/2)
    items = menu_items()
    check("calendar ctx bar", items == ["この期間を削除"], items)
    pg.click(".ctxmenu button.cmi"); pg.wait_for_timeout(250)
    check("calendar delete period", len(ST()["tasks"][1]["periods"]) == 1)
    # 入力欄フォーカス中のCtrl+Zはブラウザ標準（アプリの履歴は動かない）
    n0 = pg.evaluate("SM.histInfo().i")
    pg.click("#editor input[type=text]"); pg.keyboard.press("Control+z"); pg.wait_for_timeout(150)
    check("Ctrl+Z in input leaves app history", pg.evaluate("SM.histInfo().i") == n0)
    # 履歴上限
    for i in range(60):
        pg.evaluate("(()=>{const s=SM.getState(); s.title='h'+" + str(i) + "; SM.setState(s)})()")
    check("history capped ~50", pg.evaluate("SM.histInfo().n") <= 51)
    check("no console errors (direct edit)", not errs, errs)
    b.close()
print("FAILS:", fails)
sys.exit(1 if fails else 0)
