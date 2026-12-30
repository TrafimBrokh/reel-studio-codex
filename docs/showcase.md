# Rebuild the public gallery

All movies and posters in [the site](../site/index.html) come from original procedural artwork or rendered Reel Studio timelines. Use a Mac with the dependencies in the [setup guide](../README.md#try-it-on-a-mac). Each command expects a fresh directory. From the repository root run

```sh
python3 -B demo/make_demo.py --out work/north
python3 -B plugins/reel-studio/skills/edit/scripts/timeline.py render work/north/project.json \
  --size 720x1280 --out work/north/export
python3 -B demo/make_gallery.py --out work/gallery
python3 -B demo/make_review_demo.py --out work/review-demo
python3 -B demo/make_panorama.py --out work/panorama
```

| Film | Duration | How it was made |
| --- | ---: | --- |
| [Wild North](../site/media/north.mp4) | 10 s | [Three landscapes](../demo/make_demo.py) with six title layers and synthesized wave noise |
| [Orbit](../site/media/orbit.mp4) | 8 s | [Procedural planet and animated type](../demo/make_gallery.py) |
| [Form](../site/media/form.mp4) | 6 s | [Geometric motion and editable titles](../demo/make_gallery.py) |
| [Keep titles in frame](../site/media/review-demo.mp4) | 12 s | [Comparison](../demo/make_review_demo.py) made with original and repaired exports of a deliberately misplaced title |
| [Alpine Lookout](../site/media/panorama.mp4) | 10 s | [Looping illustration](../demo/make_panorama.py) for the website background |

The presentation files are optimized for playback. Open the regenerated projects to inspect and change the edit. The short comparison is a demonstration on a synthetic scene. Other material can produce different findings.

## Site preview and publication

```sh
python3 -B -m unittest discover -s tests -p test_site.py -v
python3 -m http.server 8765 --bind 127.0.0.1 --directory site
```

Visit `http://127.0.0.1:8765/`. The site opens in English regardless of the browser language. Use the RU button or `?lang=ru` to switch to Russian. The EN button switches back without losing the current section. All fonts, scripts and media are local to the page or the operating system. There are no tracking scripts. The [Pages workflow](../.github/workflows/pages.yml) publishes only the validated `site/` directory from `main`. Keep work files, private reviews and user footage out of that folder. Fork maintainers can enable GitHub Pages with GitHub Actions as their publishing source and update the project URLs.
