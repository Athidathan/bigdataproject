# Borg Workload Explorer

Team 32's dashboard introduces the May 2019 Borg trace and the questions behind the workload, job pattern, prediction, clustering, and reservation experiments. Each experiment page explains its charts and terms. The figure library collects the saved figures, early exports, notebook plots, and scoring screenshots.

## Build and preview

Run from the repository root with Python 3.

```sh
python dashboard/build.py
python -m http.server 8080 --bind 127.0.0.1 --directory dashboard/dist
```

Open [the local dashboard](http://127.0.0.1:8080). The build uses the Python standard library and checked-in experiment exports. The browser uses local HTML, CSS, JavaScript, and a result snapshot. It needs no Spark, API, or credentials. Run the build again after updating the experiment results.

## Deploy

For GitHub Pages, push the dashboard and workflow to the repository. In **Settings → Pages**, select **GitHub Actions** as the source. In **Actions → Deploy Borg dashboard**, run the workflow from the default branch. The deployment job reports the URL. [GitHub Pages publishing settings](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

For another static host, upload the files inside `dashboard/dist/` so that `index.html` is at the site root. The build also works under a subpath.

The deployment includes the aggregate experiment snapshot, the two prediction examples already in the report, and the report and evidence images. The main comparisons use saved validation and test results. The priority selector displays the two stored sensitivity scores. Update [figures.json](figures.json) to add a plot and its caption. Notebook plots are read from saved outputs during the build.
