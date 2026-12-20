"""Render a small GitHub profile strip from public data. Python 3.11+ and the GitHub CLI."""
import collections
import html
import json
import subprocess
import re
import time
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

USER = "hoyillai"
DAY = timedelta(days=1)
GH = "https://github.com"
API = "https://api.github.com"


def get(url):
    for attempt in range(3):
        try:
            if url.startswith(API + "/"):
                return subprocess.check_output(["gh", "api", "--hostname", "github.com", url[len(API):]], text=True)
            with urlopen(Request(url, headers={"User-Agent": "GitHub-Profile-Activity/1.0"}), timeout=20) as response:
                return response.read().decode("utf-8")
        except (OSError, subprocess.CalledProcessError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


class Calendar(HTMLParser):
    """Match each public calendar cell to the count GitHub provides in its tooltip."""
    def __init__(self):
        super().__init__()
        self.cells, self.counts = {}, {}
        self.target = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-date" in attrs and "data-level" in attrs:
            self.cells[attrs["id"]] = date.fromisoformat(attrs["data-date"])
        if tag == "tool-tip":
            self.target = attrs.get("for")

    def handle_data(self, data):
        if self.target:
            hit = re.search(r"\b(No|[0-9,]+) contributions? on ", data)
            if hit:
                self.counts[self.target] = int(hit[1].replace(",", "").replace("No", "0"))

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.target = None


def calendar(text):
    parser = Calendar()
    parser.feed(text)
    values = {d: parser.counts[key] for key, d in parser.cells.items()}
    total = re.search(r'id="js-contribution-activity-description"[^>]*>\s*([\d,]+)\s+contribution', text)
    if (not total or len(values) < 365 or (max(values)-min(values)).days+1 != len(values)
            or sum(values.values()) != int(total[1].replace(",", ""))):
        raise ValueError("Incomplete calendar, preserving previous assets")
    return values


def collect():
    url = f"{GH}/users/{USER}/contributions"
    recent = calendar(get(url))
    end = max(recent)
    records = {}
    for year in [end.year-2, end.year-1]:
        hist = calendar(get(f"{url}?from={year}-01-01&to={year}-12-31"))
        if min(hist) != date(year,1,1) or max(hist) != date(year,12,31):
            raise ValueError("Unexpected calendar range")
        records.update(hist)
    records.update(recent)
    langs = collections.Counter()
    # Include public forks, the same scope as the profile's language card.
    for page in range(1, 101):
        repos = json.loads(get(f"{API}/users/{USER}/repos?type=owner&per_page=100&page={page}"))
        for repo in repos:
            if repo["private"] or repo["owner"]["login"] != USER:
                continue
            langs.update(json.loads(get(f"{API}/repos/{USER}/{repo['name']}/languages")))
        if len(repos) < 100:
            break
    if not langs:
        raise ValueError("No language data")
    return records, langs


def sunday(d):
    return d - DAY * ((d.weekday()+1) % 7)


def summarize(days, langs):
    end = max(days)
    active = {sunday(d) for d, n in days.items() if n}
    start = sunday(end)
    if start not in active:  # current, unfinished week is a grace period
        start -= 7*DAY
    streak = 0
    while start-7*DAY*streak in active:
        streak += 1
    years = [(y, sum(n for d, n in days.items() if d.year == y)) for y in range(end.year-2, end.year+1)]
    months = collections.Counter()
    for d,v in days.items():
        months[d.year*12+d.month] += v
    monthly = [months[end.year*12+end.month-i] for i in range(11,-1,-1)]
    daily = [days[end-i*DAY] for i in range(29,-1,-1)]
    points = [(k, v/sum(langs.values())) for k, v in langs.most_common()]
    return dict(days=days, end=end, daily=daily, monthly=monthly, years=years, streak=streak, languages=points)


def snake(weeks, x, y, step, days, end, green):
    # Visit active days chronologically, moving one cell at a time between them.
    first = sunday(end)-7*DAY*(weeks-1)
    cells = [(i//7, i%7, days[first+i*DAY]) for i in range(weeks*7) if first+i*DAY <= end]
    targets = [(i,j) for i,j,v in cells if v]
    path = [(-5,3)]
    for tx,ty in [*targets, (weeks+6,3)]:
        i,j=path[-1]
        while i != tx or j != ty:
            if i != tx:
                i += 1 if tx > i else -1
            else:
                j += 1 if ty > j else -1
            path.append((i,j))
    seen = {}
    for n, pos in enumerate(path):
        seen.setdefault(pos,n)
    size=step-2
    group = [f'<clipPath id="mask"><rect width="{weeks*step}" height="{7*step}"/></clipPath>',
             f'<g transform="translate({x} {y})" clip-path="url(#mask)">']
    total = len(path)+12
    dur = max(14,round(total*.14,1))
    for i,j,v in cells:
        fill = green[min(4, v.bit_length())]
        shape = f'<rect x="{i*step+1}" y="{j*step+1}" width="{size}" height="{size}" rx="1.6"'
        group.append(shape + f' fill="{green[0]}"/>')
        if v:
            group.append(shape + f' fill="{fill}"><title>{first+(i*7+j)*DAY} · {v}</title>')
            # The same animation clock restores the full grid at the loop boundary.
            eat = seen[(i,j)]/(total-1)
            group.append(f'<animate attributeName="opacity" dur="{dur}s" repeatCount="indefinite" values="1;1;0;0;1;1" keyTimes="0;{eat:.5f};{eat+.003:.5f};0.947;0.98;1"/></rect>')
    for tail in range(4,-1,-1):
        positions = [path[0]]*tail + path + [path[-1]]*(total-len(path)-tail)
        moves = ';'.join(f"{i*step+1} {j*step+1}" for i,j in positions)
        group.append(f'<rect class="player" x="0" y="0" width="{size}" height="{size}" rx="2" fill="currentColor" opacity="{1-tail*.14:.2f}" transform="translate(-55 0)"><animateTransform attributeName="transform" type="translate" values="{moves}" dur="{dur}s" repeatCount="indefinite"/></rect>')
    return ''.join(group)+'</g>'


def draw(stats, dark=False, small=False):
    W,H = (356,204) if small else (832,166)
    ink,muted,rule = ('#f0f6fc','#a1adb9','#30363d') if dark else ('#1f2328','#59636e','#e2e7ec')
    green = (['#212830','#0e4429','#006d32','#26a641','#39d353'] if dark
             else ['#eff2f5','#aceebb','#4ac26b','#2da44e','#116329'])
    accent,blue = ('#3fb950','#58a6ff') if dark else ('#1a7f37','#0969da')
    daily, monthly, years = stats['daily'], stats['monthly'], stats['years']
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" color="{blue}">',
           f'<title>GitHub activity · {stats["end"]} · public data</title>',
           '<style>text{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums} @media (prefers-reduced-motion: reduce){.player{display:none} rect{opacity:1!important}}</style>',
           f'<linearGradient id="wash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{accent}" stop-opacity=".23"/><stop offset="1" stop-color="{accent}" stop-opacity=".015"/></linearGradient>']
    def text(x,y,v,size=13,c=muted,w=500,align='start'):
        out.append(f'<text x="{x}" y="{y}" fill="{c}" font-size="{size}" font-weight="{w}" text-anchor="{align}">{html.escape(str(v))}</text>')
    def rect(x,y,w,h,c,r=1.5):
        out.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h}" rx="{r}" fill="{c}"/>')
    def heading(x,n,label):
        size=24 if small else 29
        val=f'{n:,}'
        text(x,27,val,size,ink,650)
        space = sum(.65 if d.isdigit() else .29 for d in val)*size
        text(x+space+9,25,label,11.5 if small else 13.5)
    heading(3,sum(daily),'Last 30 days' if small else 'Contributions · 30d')
    heading(190 if small else 298, stats['streak'],'Week streak')
    # Daily contributions, with a true zero baseline.
    width=159 if small else 246
    floor=92 if small else 104
    height=46 if small else 56
    points=[(5+i*width/29,floor-v*height/max(1,max(daily)))for i,v in enumerate(daily)]
    line="M5 "+str(points[0][1])
    for (x0,y0),(x1,y1) in zip(points,points[1:]):
        mid=(x0+x1)/2
        line+=f' C{mid:.1f} {y0:.1f} {mid:.1f} {y1:.1f} {x1:.1f} {y1:.1f}'
    for ratio in (0,.5,1):
        rect(5,floor-height*ratio,width,1,rule,0)
    out += [f'<path d="{line} L{5+width} {floor} H5Z" fill="url(#wash)"/>',
            f'<path d="{line}" fill="none" stroke="{accent}" stroke-width="2.1" stroke-linecap="round"/>',
            f'<circle cx="{5+width}" cy="{points[-1][1]:.2f}" r="3.3" fill="{accent}"/>']
    out.append(snake(20 if small else 26,188 if small else 296,40,8 if small else 10,stats['days'],stats['end'],green))
    if small:
        rect(4,108,348,1,rule)
        for i,(yr,n) in enumerate(years):
            x=4+i*119
            text(x,131,yr,11.5)
            text(x+96,131,f'{n:,}',15,ink,600,'end')
            rect(x,140,96,4,rule)
            rect(x,140,96*n/max(1,max(t for _,t in years)),4,accent if i==2 else '#8c9bab')
    else:
        heading(600,sum(monthly),'12 months')
        for i,n in enumerate(monthly):
            h=max(2,n*22/max(1,max(monthly)))
            rect(771+4.9*i,27-h,3.4,h,accent if n else rule,1)
        for i,(yr,n) in enumerate(years):
            y=53+24*i
            text(601,y,yr,12.5)
            rect(647,y-8,127,6,rule,3)
            rect(647,y-8,127*n/max(1,max(t for _,t in years)),6,accent if i==2 else '#8c9bab',3)
            text(828,y,f'{n:,}',13.5,ink,600,'end')
    # The legend is weighted by language bytes in the public repositories.
    langs=stats['languages']
    if len(langs)>6 or small and len(langs)>4:
        keep=3 if small else 5
        langs=langs[:keep]+[('Other',sum(p for _,p in langs[keep:]))]
    palette={'Python':'#3572a5','Swift':'#f05138','HTML':'#e6a226','Shell':'#6eae76','Dockerfile':'#389ad6','JavaScript':'#dfb317','Other':'#8c959f'}
    y=158 if small else 126
    pos=4
    cols=[palette.get(k,['#3572a5','#f05138','#7666d8','#259c87','#c19c3c','#8c959f'][i])for i,(k,p) in enumerate(langs)]
    for i,(_,p) in enumerate(langs):
        extent=(W-8)*p
        rect(pos,y,max(.1,extent-1.4),5 if small else 6,cols[i],1.7)
        pos+=extent
    labelsize=10.5 if small else 13
    labels=[(k if len(k)<=(8 if small else 11) else k[:(6 if small else 9)]+"…",f'{100*p:.1f}%')for k,p in langs]
    widths=[16+(len(k)+len(p)+1)*labelsize*.545 for k,p in labels]
    gap=(W-8-sum(widths))/max(1,len(labels)-1)
    if gap<10:
        labelsize *= (W-8-30*len(labels))/sum(widths)
        widths=[16+(len(k)+len(p)+1)*labelsize*.545 for k,p in labels]
        gap=(W-8-sum(widths))/max(1,len(labels)-1)
    pos=4
    for i,(name,pct) in enumerate(labels):
        ty=188 if small else 157
        out.append(f'<circle cx="{pos+4:.2f}" cy="{ty-4.2}" r="{3.4 if small else 4}" fill="{cols[i]}"/>')
        out.append(f'<text x="{pos+14:.1f}" y="{ty}" font-size="{labelsize}" fill="{ink}" font-weight="550">{html.escape(name)}<tspan dx="5" fill="{muted}" font-weight="400">{pct}</tspan></text>')
        pos+=widths[i]+gap
    return '\n'.join(out)+'\n</svg>\n'


def main():
    stats=summarize(*collect())
    destination=Path("build")
    destination.mkdir(exist_ok=True)
    for name,small in [('activity',False),('mobile',True)]:
        for mode in ['light','dark']:
            (destination/f'{name}-{mode}.svg').write_text(draw(stats,mode=='dark',small), encoding='utf-8')
    print('Public activity through',stats['end'],'· 30 days',sum(stats['daily']),'· weekly streak',stats['streak'],'· years',stats['years'])


if __name__ == '__main__':
    main()
