# Source-backed quantitative plot example

Data: Luna et al. (2021), Processes 9, 1560, Table 4.
https://doi.org/10.3390/pr9091560 — article CC BY 4.0.
https://creativecommons.org/licenses/by/4.0/

All four reported species and RMSE values are transcribed unchanged. The right
panel calculates 100*(mechanistic-hybrid)/mechanistic. It is a state-specific
comparison of DS1 fitted errors; do not claim independent validation, uncertainty
intervals, a comparison between species, or general hybrid superiority.
No raw DS2 trajectories are supplied or invented. The table caption in the source
mentions parameters, but its column headings and surrounding Results describe
RMSE/R²; the numeric column bindings use that actual table body.

Run from the runtime: `python scientific_plotting.py examples/scientific_plot_luna2021/plot.json --output PATH`.
Python is the default; select `backend: matlab` only with an installed licensed
MATLAB executable. Output is pending the existing scientific/visual figure review.
