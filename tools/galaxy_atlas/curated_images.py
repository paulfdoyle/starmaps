"""Reviewed, unannotated Hubble renditions with publisher pointing metadata.

Small screen JPEGs only. Catalogue coordinates and distances are never replaced
with press-release values. Their finite fields do not measure extended halos.
"""
import json
from pathlib import Path
from catalogue import DEFAULT_DATA, now, read_payload
from image_sources import acquire_observation, HUBBLE_POLICY

# name, publisher id, title, RA h/m/s, Dec d/m/s, FOV arcmin, north left degrees,
# full credit, band, field note. North right is negative in our registration.
REGISTRY=[
 ('NGC5194','heic0506a','Whirlpool · Hubble ACS',(13,29,52.34),(47,12,47.43),(9.56,6.64),-91.9,
  'NASA, ESA, S. Beckwith (STScI), and The Hubble Heritage Team (STScI/AURA)',
  'Optical / near infrared ACS B/V/H-alpha+[N II]/I composite',
  'Bright M51 disc and companion NGC 5195; finite Hubble mosaic, not the full faint tidal halo.'),
 ('NGC1300','opo0501a','Barred spiral NGC 1300 · Hubble ACS',(3,19,40.62),(-19,24,43.38),(5.54,3.16),-29.9,
  'NASA, ESA, and The Hubble Heritage Team (STScI/AURA)',
  'Optical / near infrared ACS B/V/H-alpha/I composite',
  'Hubble field of the bar and spiral arms; faint outskirts may extend beyond the mosaic.'),
 ('NGC3031','heic0710a','Bode’s Galaxy M81 · Hubble ACS',(9,55,33.86),(69,4,20.12),(18.85,12.67),114.,
  'NASA, ESA and the Hubble Heritage Team (STScI/AURA). Acknowledgment: A. Zezas and J. Huchra (Harvard-Smithsonian Center for Astrophysics)',
  'Optical / near infrared ACS B/V/I composite',
  'Hubble mosaic of the bright disc; the wider survey images retain the more extended outskirts.'),
 ('NGC5457','heic0602a','Pinwheel M101 · Hubble / ground composite',(14,3,34.71),(54,18,3.65),(13.20,10.32),-3.5,
  'European Space Agency & NASA. Acknowledgements: K.D. Kuntz (GSFC), F. Bresolin (University of Hawaii), J. Trauger (JPL), J. Mould (NOAO), Y.-H. Chu (University of Illinois, Urbana); image processing: Davide De Martin (ESA/Hubble); CFHT: Canada-France-Hawaii Telescope/J.-C. Cuillandre/Coelum; NOAO: George Jacoby, Bruce Bohannan, Mark Hanna/NOAO/AURA/NSF',
  'Optical / near infrared B/V/I Hubble plus ground-based composite',
  'Hubble plus ground-based bright-disc composite, inspector-only: published pointing/FOV does not reliably align this rendition with the catalogue nucleus. The 3D model uses the registered wider survey observation. This is not a pure-HST image or a complete halo view.'),
 ('NGC4594','heic2506a','Sombrero · Hubble ACS (2025)',(12,39,59.32),(-11,37,16.78),(9.54,5.65),-4.8,
  'ESA/Hubble & NASA, K. Noll',
  'Optical ACS B/V/r composite',
  'Hubble mosaic of the bright bulge and dusty disc; diffuse halo extends beyond this field.'),
]


def acquire_all(data=DEFAULT_DATA):
    data=Path(data).resolve();rows={g['name']:g for g in read_payload(data/'galaxies.sqlite3')['galaxies']};records={}
    for name,id,title,ra,dec,fov,north,credit,band,coverage in REGISTRY:
        if name not in rows:continue
        sign=-1 if dec[0]<0 else 1
        spec=dict(id=id,title=title,band=band,url=f'https://cdn.esahubble.org/archives/images/screen/{id}.jpg',
                  source_page=f'https://esahubble.org/images/{id}/',credit=credit,policy_url=HUBBLE_POLICY,
                  fov_width_deg=fov[0]/60,fov_height_deg=fov[1]/60,centre_ra_deg=(ra[0]+ra[1]/60+ra[2]/3600)*15,
                  centre_dec_deg=sign*(abs(dec[0])+dec[1]/60+dec[2]/3600),north_left_deg=north,coverage=coverage,
                  license_label='CC BY 4.0',layer='esa-hubble',
                  registration_precision='Approximate TAN registration from publisher pointing, field and orientation; not a calibrated FITS WCS.',
                  choice='Reviewed Hubble rendition for this identified galaxy; wider survey and earlier originals retained for comparison.')
        spec['use_for_model']=name!='NGC5457'
        if name=='NGC5457':spec['registration_warning']='Publisher pointing/FOV predicts the catalogue nucleus at UV (0.757,0.240), inconsistent with the visible nucleus near the image centre. Inspector-only until independent astrometric registration; the model uses its coordinate-centred survey observation.'
        photo=acquire_observation(spec,data)
        photo['qa']=dict(width=photo['width'],height=photo['height'],kind='Reviewed publisher observation, finite field and source metadata')
        records[str(rows[name]['pgc'])]=photo
        print(f"{name}: {id}, {photo['width']} x {photo['height']}",flush=True)
    (data/'curated-images.json').write_text(json.dumps(dict(created_at=now(),records=records),indent=2)+'\n')
    return records


if __name__=='__main__':acquire_all()
