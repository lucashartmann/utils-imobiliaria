# Performance notes

## 2026-12-16

Measured on Windows 11, Python 3.11.9 from the project `.venv` (OpenCV 4.11, 12 logical cores).
Other jobs were running on the machine at the same time, so old and new code were run interleaved
and the table shows the median.

| Metric | Before | After |
|---|---|---|
| `detectar_logos`, 44 real photos (`Imagens/upamaroti`), 3 runs | 43.7 s | 13.6 s |
| `detectar_logos`, 36 real photos (`Imagens/wimoveis-...`), 3 runs | 17.4 s | 5.0 s |
| `detectar_logos`, 17 real photos (`Imagens/sao luis`), 1 run | 12.4 s | 4.0 s |
| `import view.app` (startup imports), 5 runs | 415 ms | 119 ms |
| Start to a built main window (`App(root)` + `update()`), 5 runs | 758 ms | 411 ms |

### What changed

1. **Logo search (`utils/detector_logo.py`).** A cProfile run showed `cv2.matchTemplate` taking
   36 of 45 s in `detectar_logos`. The gradient fields carried an all-zero third channel, which adds
   nothing to `TM_CCORR_NORMED` but costs about 30% more time. They now have two channels. The
   matches of the photos in a group now run on a shared thread pool, because OpenCV releases the
   GIL. Results are added in the original order, so the masks are bit-identical: a SHA-1 of every
   mask, origin and count, plus the logo library files written, matched before and after on all
   three folders.
2. **Startup (`view/app.py`).** `requests`, `bs4` and the site extractors that import `bs4` were
   loaded when the window opened, but they are only needed to download photos. They are now
   imported in the functions that use them. With mocked network calls, `_listar_imagens` and
   `_baixar_imagens` gave the same URLs and the same files before and after for Auxiliadora,
   Crédito Real, Zimmer, Azenha, Chaves na Mão and Multiimob URLs.

   End-to-end check: a script built the real `App` window under `root.mainloop()`, with
   `requests.get` and `requests.Session.get` mocked. It ran `App.extracao` for the same six URLs
   on the old code (`ed93786`) and on the new code (`62cd29b`). Both gave the same progress bar
   values, image-tree items and downloaded files (4 images in 3 folders), with no exceptions. The
   window was closed at the end. The harness must run under `mainloop()`: `extracao` calls
   `root.after` from a worker thread, which Tkinter rejects when the window is only pumped with
   `root.update()`.

### Method

- Logo detection: a script that calls `detectar_logos(fotos, pasta_biblioteca=<temp copy of Logos/>)`
  for each folder, timed with `time.perf_counter()`, and hashes the results. The old code was a
  copy of `utils/` from the previous commit, run alternately with the new code.
- Startup: a script that times `import view.app` and then `tk.Tk()` + `App(root)` + `root.update()`
  in a fresh process with an empty working directory. Old (`git archive` of the previous commit)
  and new were run alternately five times.

### Not changed

- `_aprender_logos` spends about 5 s in `np.median`/`np.partition` over the stacked gradients. That
  is the algorithm itself; a faster approximation would change the masks.
- LaMa inpainting (`utils/removedor_logo.py`) already loads torch and the model lazily, once.
  It was not benchmarked: the model file is not in the repo and would have to be downloaded.
- Photo downloads already run 8 at a time with one `requests.Session` per thread.
- Dependencies: `selenium`, `webdriver-manager` and `playwright` overlap (both are used as
  fallbacks for rendering), and the PyInstaller bundle size was not measured because the build
  downloads the LaMa model and Chromium. Peak RAM was not measured.
