"""Render the cards as one self-contained HTML story.

Everything (styles, script, content) is inline. The page loads nothing from
the network, and a Content-Security-Policy tag makes the browser enforce that.
"""

from __future__ import annotations

from html import escape

from .cards import THEMES, Card

_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;background:#07060b;color:#fff;overflow:hidden;
font-family:ui-rounded,"SF Pro Rounded","Avenir Next","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
-webkit-font-smoothing:antialiased;user-select:none;-webkit-user-select:none}
#stage{position:fixed;inset:0;display:grid;place-items:center}
#phone{position:relative;height:min(100vh,177.78vw);height:min(100dvh,177.78vw);aspect-ratio:9/16;
overflow:hidden;container-type:size;background:#000}
@media(min-width:700px){#phone{height:min(94vh,900px);border-radius:28px;box-shadow:0 30px 120px rgba(0,0,0,.7)}}
.card{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;gap:3cqw;
padding:17cqw 8cqw 13cqw;opacity:0;visibility:hidden;transition:opacity .35s ease,visibility .35s;
background:linear-gradient(160deg,var(--c1),var(--c2))}
.card.on{opacity:1;visibility:visible}
.card::before,.card::after{content:"";position:absolute;border-radius:50%;background:var(--ac);opacity:.13;pointer-events:none}
.card::before{width:95cqw;height:95cqw;right:-38cqw;top:-28cqw}
.card::after{width:70cqw;height:70cqw;left:-30cqw;bottom:-24cqw;opacity:.09}
.card>*{position:relative;z-index:1}
.kicker{font-size:3.6cqw;font-weight:800;letter-spacing:.32em;text-transform:uppercase;color:var(--ac)}
.title{font-size:7.4cqw;font-weight:800;line-height:1.08;letter-spacing:-.01em;text-wrap:balance}
.big{font-size:21cqw;font-weight:900;line-height:1;letter-spacing:-.03em;color:var(--ac);
white-space:nowrap;margin-top:3cqw;overflow:hidden;text-overflow:ellipsis;padding-bottom:.12em}
.sub{font-size:4.5cqw;line-height:1.35;font-weight:500;opacity:.92;white-space:pre-line;text-wrap:pretty}
.quote{font-size:3.7cqw;line-height:1.4;font-style:italic;opacity:.85;border-left:.8cqw solid var(--ac);
padding-left:3.5cqw;margin-top:2cqw;overflow-wrap:anywhere}
.rows{display:flex;flex-direction:column;gap:2.6cqw;margin-top:4cqw}
.row .top{display:flex;justify-content:space-between;align-items:baseline;gap:3cqw;font-size:4.1cqw;font-weight:700}
.row .top span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .top span:last-child{opacity:.85;font-variant-numeric:tabular-nums;white-space:nowrap;max-width:58%;overflow:hidden;text-overflow:ellipsis;flex-shrink:0}
.row.plain .top span:last-child{color:var(--ac);opacity:1}
.row.plain{padding:1.4cqw 0;border-bottom:1px solid rgba(255,255,255,.16)}
.track{height:2.2cqw;border-radius:2cqw;background:rgba(255,255,255,.14);margin-top:1.3cqw;overflow:hidden}
.bar{height:100%;border-radius:2cqw;background:var(--ac);width:0;transition:width .9s cubic-bezier(.2,.8,.2,1) .25s}
.card.on .bar{width:var(--w)}
.card.on .kicker,.card.on .title,.card.on .big,.card.on .sub,.card.on .quote,.card.on .row{animation:rise .6s both}
.card.on .title{animation-delay:.06s}.card.on .big{animation-delay:.16s}.card.on .sub{animation-delay:.28s}
.card.on .quote{animation-delay:.36s}.card.on .row{animation-delay:calc(.3s + var(--i)*.07s)}
@keyframes rise{from{opacity:0;transform:translateY(5cqw)}to{opacity:1;transform:none}}
.mark{position:absolute;left:8cqw;bottom:5cqw;font-size:3cqw;font-weight:700;letter-spacing:.14em;opacity:.55;z-index:1}
#bars{position:absolute;top:3.2cqw;left:4cqw;right:4cqw;display:flex;gap:1cqw;z-index:5}
#bars i{flex:1;height:.9cqw;border-radius:1cqw;background:rgba(255,255,255,.28);overflow:hidden}
#bars i.done{background:#fff}
#bars i.now::after{content:"";display:block;height:100%;background:#fff;animation:fill var(--dur) linear forwards}
#phone.paused #bars i.now::after{animation-play-state:paused}
@keyframes fill{from{width:0}to{width:100%}}
#prev,#next{position:absolute;top:0;bottom:0;z-index:4;cursor:pointer}
#prev{left:0;width:32%}#next{right:0;width:68%}
#hint{position:fixed;bottom:10px;left:0;right:0;text-align:center;font-size:12px;opacity:.4;pointer-events:none}
@media(max-width:699px){#hint{display:none}}
@media(prefers-reduced-motion:reduce){.card.on *{animation:none!important}.bar{transition:none}}
"""

_JS = """
(function(){
var cards=[].slice.call(document.querySelectorAll('.card')),bars=document.getElementById('bars'),
phone=document.getElementById('phone'),i=0,timer=null,DUR=6000,auto=true;
cards.forEach(function(){bars.appendChild(document.createElement('i'))});
phone.style.setProperty('--dur',DUR+'ms');
function fit(c){var b=c.querySelector('.big');if(!b)return;b.style.fontSize='';b.style.width='max-content';
var w=b.offsetWidth,room=c.clientWidth-parseFloat(getComputedStyle(c).paddingLeft)*2;b.style.width='';
if(w>room)b.style.fontSize=(21*Math.max(.36,room/w*.985))+'cqw';}
function show(n){i=Math.max(0,Math.min(cards.length-1,n));
cards.forEach(function(c,k){c.classList.toggle('on',k===i)});
[].forEach.call(bars.children,function(b,k){b.className=k<i?'done':'';});
void bars.offsetWidth;if(auto)bars.children[i].className='now';else bars.children[i].className='done';
fit(cards[i]);clearTimeout(timer);
if(auto&&i<cards.length-1)timer=setTimeout(function(){show(i+1)},DUR);}
function go(d){auto=false;show(i+d);}
document.getElementById('next').onclick=function(){go(1)};
document.getElementById('prev').onclick=function(){go(-1)};
document.addEventListener('keydown',function(e){
if(e.key==='ArrowRight'||e.key===' '){e.preventDefault();go(1)}
if(e.key==='ArrowLeft'){e.preventDefault();go(-1)}
if(e.key==='r'||e.key==='R'){auto=true;show(0)}});
var x0=null;
phone.addEventListener('touchstart',function(e){x0=e.touches[0].clientX},{passive:true});
phone.addEventListener('touchend',function(e){if(x0===null)return;var dx=e.changedTouches[0].clientX-x0;
if(Math.abs(dx)>40){go(dx<0?1:-1);e.preventDefault()}x0=null});
window.addEventListener('resize',function(){fit(cards[i])});
show(0);
})();
"""


def _card_html(card: Card) -> str:
    c1, c2, accent = THEMES[card.theme % len(THEMES)]
    parts = [
        f'<section class="card" data-id="{escape(card.id)}" style="--c1:{c1};--c2:{c2};--ac:{accent}">',
        f'<div class="kicker">{escape(card.kicker)}</div>',
        f'<h2 class="title">{escape(card.title)}</h2>',
    ]
    if card.big:
        parts.append(f'<div class="big">{escape(card.big)}</div>')
    if card.sub and card.id != "awards":
        parts.append(f'<p class="sub">{escape(card.sub)}</p>')
    if card.quote:
        parts.append(f'<blockquote class="quote">“{escape(card.quote)}”</blockquote>')
    if card.rows:
        parts.append('<div class="rows">')
        for i, row in enumerate(card.rows):
            plain = row.frac is None
            parts.append(
                f'<div class="row{" plain" if plain else ""}" style="--i:{i}">'
                f'<div class="top"><span>{escape(row.label)}</span><span>{escape(row.value)}</span></div>'
            )
            if not plain:
                parts.append(
                    f'<div class="track"><div class="bar" style="--w:{max(row.frac, 0.02) * 100:.1f}%"></div></div>'
                )
            parts.append("</div>")
        parts.append("</div>")
    if card.sub and card.id == "awards":
        parts.append(f'<p class="sub" style="margin-top:4cqw;font-size:3.6cqw;opacity:.7">{escape(card.sub)}</p>')
    parts.append('<div class="mark">CHATWRAPPED</div></section>')
    return "".join(parts)


def render_html(cards: list[Card], title: str) -> str:
    body = "\n".join(_card_html(c) for c in cards)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<meta name="referrer" content="no-referrer">
<title>{escape(title)} · Chat Wrapped</title>
<style>{_CSS}</style>
</head>
<body>
<div id="stage"><div id="phone">
<div id="bars"></div>
{body}
<div id="prev" aria-label="Previous card"></div><div id="next" aria-label="Next card"></div>
</div></div>
<div id="hint">tap or use ← → to move · R to replay</div>
<script>{_JS}</script>
</body>
</html>
"""
