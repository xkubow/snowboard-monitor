import sys, json, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import monitor as m

def row(d, cells, name="Jiří Cejpek"):
    return f'''<tr id="weekRow_x" title="Snowboardingová škola &gt; {name}"><td><a href="index.php?date={d}&amp;view=reservations&amp;subview=week&amp;type=2&amp;category=2" class="week_view_subtype_label">Snowboardingová škola</a></td>
<td><table class="reserv_week_view_day_row"><tbody><tr>{cells}</tr></tbody></table></td></tr>'''
C='<td class="reserv_week_view_day_row_td reserv_week_view_day_row_td_closed" style="width:{}px;" title="zavřeno / nelze rezervovat"></td>'
F='<td class="reserv_week_view_day_row_td" style="width:{}px;" title="volný časový slot: {}"> </td>'
R='<td class="reserv_week_view_day_row_td reserv_week" style="width:{}px; background-color: #CC3300;" title="rezervace: {} (věk: 13, zdatnost: začátečník), autor: X"></td>'
ski='<tr id="weekRow_y" title="Lyžařská škola &gt; Pavel Bartoš"><td><a class="week_view_subtype_label" href="index.php?date=19-12-2026">x</a></td><td><table class="reserv_week_view_day_row"><tr>'+F.format(560,"07:00 - 21:00")+'</tr></table></td></tr>'

old_html = "<table>" + row("17-12-2026", C.format(320)+F.format(120,"15:00 - 18:00")+C.format(120)) \
  + row("19-12-2026", C.format(80)+R.format(40,"09:00 - 10:00")+R.format(80,"10:00 - 12:00")+C.format(360)) \
  + row("19-12-2026", C.format(560), name="Tomáš Tůma.") + ski + "</table>"
# nový stav: 17.12. sa 15-16 zarezervovalo, Tůma pridal voľno 13-17 v sobotu
new_html = "<table>" + row("17-12-2026", C.format(320)+R.format(40,"15:00 - 16:00")+F.format(80,"16:00 - 18:00")+C.format(120)) \
  + row("19-12-2026", C.format(80)+R.format(40,"09:00 - 10:00")+R.format(80,"10:00 - 12:00")+C.format(360)) \
  + row("19-12-2026", C.format(240)+F.format(160,"13:00 - 17:00")+C.format(160), name="Tomáš Tůma.") + ski + "</table>"

def state(h):
    s={}
    for (i,iso),segs in m.parse_week(h).items():
        s.setdefault(iso,{})[i]={str(k):v for k,v in m.to_slots(segs).items()}
    return json.loads(json.dumps(s))

o, n = state(old_html), state(new_html)
assert "Pavel Bartoš" not in json.dumps(o), "lyžiari sa nemajú sledovať"
assert "Tomáš Tůma" in o["2026-12-19"]
print(m.day_overview(o["2026-12-19"]["Jiří Cejpek"]))
ch = m.diff(o, n)
for c in ch: print(c)
assert len(ch) == 2
print(); print(m.build_change_message(ch, n)); print(); print(m.build_start_message(n))
assert m.diff(o, o) == []
print("\nOK")
