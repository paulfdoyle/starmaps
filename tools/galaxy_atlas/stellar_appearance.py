"""Conservative catalogue estimates and approximate visible blackbody colour."""
import math
from html.parser import HTMLParser
from urllib.parse import urlsplit


class Reference(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.label = ''
        self.url = None

    def handle_starttag(self, tag, attrs):
        url = dict(attrs).get('href', '')
        if tag == 'a' and urlsplit(url).scheme == 'https':
            self.url = url

    def handle_data(self, text):
        self.label += text


def estimate(value, plus, minus, limit, reference, column, planet):
    if value is None or not math.isfinite(value) or value <= 0 or limit != 0:
        return None  # Limits and absent measurements never become physical radii.
    ref = Reference()
    ref.feed(reference or '')
    return dict(value=value, error_plus=plus, error_minus=minus,
                reference=ref.label.strip() or 'NASA Exoplanet Archive',
                reference_url=ref.url, source_column=column, source_planet=planet)


def choose(candidates):
    unique = {tuple(sorted(v.items())): v for v in candidates if v}
    def rank(v):
        errors = [abs(e) for e in (v['error_plus'], v['error_minus'])
                  if e is not None and math.isfinite(e)]
        return (max(errors)/v['value'] if len(errors) == 2 else math.inf,
                v['reference_url'] or '', v['value'], v['source_planet'])
    ordered = sorted(unique.values(), key=rank)
    return ordered[0] if ordered else None  # Published value, never an average.


def blackbody_rgb(kelvin):
    # Planck spectrum and analytic CIE 1931 fits (Wyman et al. 2013).
    # Display approximation, not an observed resolved RGB photograph.
    xyz = [0., 0., 0.]
    g = lambda w,m,a,b: math.exp(-.5*((w-m)*(a if w < m else b))**2)
    for w in range(380, 781, 5):
        power = (560/w)**5 / math.expm1(1.438776877e7/(w*kelvin))
        cmf = [1.056*g(w,599.8,.0264,.0323)+.362*g(w,442,.0624,.0374)-.065*g(w,501.1,.049,.0382),
               .821*g(w,568.8,.0213,.0247)+.286*g(w,530.9,.0613,.0322),
               1.217*g(w,437,.0845,.0278)+.681*g(w,459,.0385,.0725)]
        xyz = [v+power*c for v,c in zip(xyz,cmf)]
    x,y,z = xyz
    rgb = [max(0.,3.2406*x-1.5372*y-.4986*z),
           max(0.,-.9689*x+1.8758*y+.0415*z),
           max(0.,.0557*x-.204*y+1.057*z)]
    peak = max(rgb)
    encode = lambda v: 12.92*v if v <= .0031308 else 1.055*v**(1/2.4)-.055
    return [round(255*encode(c/peak)) for c in rgb]
