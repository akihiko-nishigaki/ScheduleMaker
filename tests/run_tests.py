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
    b.close()
print("FAILS:", fails)
sys.exit(1 if fails else 0)
