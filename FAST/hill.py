import os
import sys
import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.stats import t as t_dist
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.ticker import MultipleLocator

# Use Arial if available, otherwise fall back to the default sans-serif
if 'Arial' in [f.name for f in fm.fontManager.ttflist]:
    plt.rcParams['font.family'] = 'Arial'
else:
    plt.rcParams['font.family'] = 'sans-serif'


# Error-bar types computed from replicate rows (-eb) and how they're labeled
ERROR_BAR_LABELS = {'sd': 'SD', 'sem': 'SEM', 'ci95': '95% CI', 'range': 'min-max range'}


def hill_func(pCa, Smin, Smax, Ca50, n):
    Ca = 10.0 ** (-pCa)
    return Smin + (Smax - Smin) * Ca**n / (Ca50**n + Ca**n)


def _short_label(stem):
    '''
    Truncate a filename stem to the text before its first underscore, e.g.
    "WT_pCa_speed_extraSlides" -> "WT" - used for both the legend and the
    output filenames so a descriptive input name doesn't clutter either.
    '''
    return stem.split('_')[0]


def _normalize_curve(speed_data, data_file, errors=None):
    '''
    Min-max scale speed_data to [0, 1] using this curve's own min/max (not
    shared across curves), so e.g. a 500 nm/s max and a 1000 nm/s max both
    become 1.0 on their own curve. Error bars are scaled by the same factor.
    Returns (speed_data, errors).
    '''
    lo, hi = speed_data.min(), speed_data.max()
    if hi == lo:
        sys.exit(f"Cannot normalize {data_file}: all speed values are identical (no range to normalize)")
    if errors is not None:
        errors = dict(errors, bars=errors['bars'] / (hi - lo))
    return (speed_data - lo) / (hi - lo), errors


def _replicate_errors(speeds, kind):
    '''
    (lower, upper) error-bar lengths around the mean for the replicate speeds
    measured at one pCa. NaN (no error bar) if there is only one replicate.
    '''
    n = len(speeds)
    if n < 2:
        return np.nan, np.nan
    if kind == 'range':
        return speeds.mean() - speeds.min(), speeds.max() - speeds.mean()
    err = speeds.std(ddof=1)
    if kind in ('sem', 'ci95'):
        err /= np.sqrt(n)
    if kind == 'ci95':
        err *= t_dist.ppf(0.975, df=n - 1)
    return err, err


def _load_pca_speed(data_file, speed_col, pca_col, baseline_subtract, error_bars=None, error_col=None):
    '''
    Read data_file, pick out the pCa/speed columns (case-insensitive), average
    any duplicate pCa values, and optionally subtract the pCa 9 baseline.
    Returns (pCa_data, speed_data, errors) as sorted-by-pCa numpy arrays.

    errors is None unless error bars were requested, either as a type to
    compute from the replicate rows at each pCa (error_bars, a key of
    ERROR_BAR_LABELS) or as a column of precomputed values (error_col).
    Otherwise it's a dict with the bars' 'label', their 'bars' lengths as a
    2xN (lower, upper) array, and the number of rows 'n' at each pCa.
    Subtracting the baseline shifts the points but not their error bars.
    '''
    ext = os.path.splitext(data_file)[1].lower()
    if ext in ('.xlsx', '.xls'):
        df = pd.read_excel(data_file)
    elif ext == '.csv':
        df = pd.read_csv(data_file)
    else:
        sys.exit(f"Unsupported file format '{ext}'. Use .csv, .xls, or .xlsx")

    # Case-insensitive column matching
    col_map  = {c.strip().lower(): c for c in df.columns}
    pca_key  = pca_col.strip().lower()
    spd_key  = speed_col.strip().lower()
    if pca_key not in col_map:
        sys.exit(f"pCa column '{pca_col}' not found in {data_file}. Use -p to specify the column name.")
    if spd_key not in col_map:
        available = [c for c in df.columns if any(k in c.lower() for k in ('vel','speed','spd'))]
        hint = f"  Available velocity columns: {available}" if available else ""
        sys.exit(f"Speed column '{speed_col}' not found in {data_file}.{hint}\nUse -c to specify the column name.")

    columns = [col_map[pca_key], col_map[spd_key]]
    names   = ['pca', 'speed']
    if error_col is not None:
        err_key = error_col.strip().lower()
        if err_key not in col_map:
            sys.exit(f"Error column '{error_col}' not found in {data_file}. Available columns: {list(df.columns)}")
        columns.append(col_map[err_key])
        names.append('error')

    df = df[columns].copy()
    df.columns = names
    df = df.dropna(subset=['pca', 'speed'])
    df['pca']   = df['pca'].astype(float)
    df['speed'] = df['speed'].astype(float)

    # Average any duplicate pCa values
    grouped    = df.groupby('pca')['speed'].mean().sort_index()
    pCa_data   = grouped.index.values
    speed_data = grouped.values

    errors = None
    if error_col is not None:
        if df['pca'].duplicated().any():
            sys.exit(f"{data_file} has several rows for the same pCa, so the '{error_col}' column can't be used as "
                     "error bars. Use -eb to compute them from those rows instead.")
        bars = df.set_index('pca')['error'].astype(float).sort_index().values
        if (bars < 0).any():
            sys.exit(f"Error column '{error_col}' in {data_file} contains negative values")
        errors = {'label': error_col.strip(), 'bars': np.array([bars, bars]), 'n': None}
    elif error_bars is not None:
        replicates = [df.loc[df['pca'] == p, 'speed'].values for p in pCa_data]
        errors = {'label': ERROR_BAR_LABELS[error_bars],
                  'bars':  np.array([_replicate_errors(r, error_bars) for r in replicates]).T,
                  'n':     np.array([len(r) for r in replicates])}
        single = [f"{p:g}" for p, n in zip(pCa_data, errors['n']) if n < 2]
        if single:
            print(f"Warning: only one speed value at pCa {', '.join(single)} in {data_file} - no error bar there")

    # Optionally subtract pCa 9 baseline so that no-calcium speed = 0
    if baseline_subtract:
        pca9_mask = np.isclose(pCa_data, 9.0)
        if pca9_mask.any():
            speed_data = speed_data - speed_data[pca9_mask][0]
        else:
            print(f"Warning: no pCa 9 data found in {data_file} — baseline subtraction skipped")

    if len(pCa_data) < 4:
        sys.exit(f"At least 4 distinct pCa values are required for the 4-parameter fit ({data_file})")

    return pCa_data, speed_data, errors


def _fit_hill(pCa_data, speed_data, fix_smin=False):
    '''
    Fit the Hill equation to pCa_data/speed_data and return a dict of
    everything needed to report and plot the result, including the speed at
    pCa50 (the midpoint of the fitted curve, i.e. (Smin+Smax)/2 - this is
    exact regardless of Ca50/n, since at Ca=Ca50 the Hill term is always 1/2)
    and its 95% confidence interval where computable.

    If fix_smin is True, Smin is fixed at exactly 0 (a 3-parameter fit over
    Smax/Ca50/n instead of 4). This only makes sense once the data has
    already been re-centered around a true zero baseline - callers pair this
    with baseline-subtracting the raw data first (see run_hill_fit/
    run_hill_fit_compare), otherwise forcing the curve through 0 when the
    data's real floor is well above 0 distorts every other parameter.
    '''
    Smax0  = float(speed_data.max())
    Ca50_0 = 10.0 ** (-float(np.median(pCa_data)))
    n0     = 2.0

    if fix_smin:
        def _model(pCa, Smax, Ca50, n):
            return hill_func(pCa, 0.0, Smax, Ca50, n)
        p0     = [Smax0, Ca50_0, n0]
        bounds = ([Smax0 * 0.5, 1e-10, 0.1],
                  [Smax0 * 3,  1e-3,  20.0])
    else:
        def _model(pCa, Smin, Smax, Ca50, n):
            return hill_func(pCa, Smin, Smax, Ca50, n)
        p0     = [0.0, Smax0, Ca50_0, n0]
        bounds = ([-Smax0 * 0.2, Smax0 * 0.5, 1e-10, 0.1],
                  [ Smax0 * 0.2, Smax0 * 3,  1e-3,  20.0])

    try:
        popt, pcov = curve_fit(_model, pCa_data, speed_data, p0=p0, bounds=bounds, maxfev=50000)
    except RuntimeError as e:
        sys.exit(f"Curve fitting failed: {e}")

    if fix_smin:
        Smax_fit, Ca50_fit, n_fit = popt
        Smin_fit = 0.0
        # Expand back to the full 4-parameter (Smin,Smax,Ca50,n) representation
        # so downstream code doesn't need to special-case the fixed-Smin case;
        # Smin's row/column in the covariance matrix are exactly 0, correctly
        # reflecting that it carries no uncertainty (it isn't estimated)
        popt = np.array([Smin_fit, Smax_fit, Ca50_fit, n_fit])
        full_pcov = np.zeros((4, 4))
        full_pcov[1:, 1:] = pcov
        pcov = full_pcov
        num_fit_params = 3
    else:
        Smin_fit, Smax_fit, Ca50_fit, n_fit = popt
        num_fit_params = 4

    pCa50_fit   = -np.log10(Ca50_fit)
    perr        = np.sqrt(np.diag(pcov))
    # 95% CI: t-critical for n_data - num_fit_params degrees of freedom
    t_crit      = t_dist.ppf(0.975, df=max(len(pCa_data) - num_fit_params, 1))
    ci          = t_crit * perr
    # pCa50 CI via error propagation: d(pCa50)/d(Ca50) = -1/(Ca50 * ln10)
    pCa50_ci    = t_crit * perr[2] / (Ca50_fit * np.log(10))
    speed_pred  = hill_func(pCa_data, *popt)
    ss_res      = np.sum((speed_data - speed_pred) ** 2)
    ss_tot      = np.sum((speed_data - np.mean(speed_data)) ** 2)
    r_squared   = 1.0 - ss_res / ss_tot if ss_tot > 0 else float('nan')
    rmse        = np.sqrt(np.mean((speed_data - speed_pred) ** 2))

    # Speed at pCa50 = (Smin+Smax)/2 exactly (the Hill term is 1/2 at Ca=Ca50
    # regardless of Ca50/n), with its CI via error propagation through
    # Smin/Smax and their covariance (0 contribution from Smin when fixed)
    speed_at_pCa50    = (Smin_fit + Smax_fit) / 2.0
    var_speed_pCa50   = 0.25 * (pcov[0, 0] + pcov[1, 1] + 2 * pcov[0, 1])
    if np.isfinite(var_speed_pCa50) and var_speed_pCa50 >= 0:
        speed_at_pCa50_ci = t_crit * np.sqrt(var_speed_pCa50)
    else:
        speed_at_pCa50_ci = None

    return {
        'popt': popt, 'pcov': pcov, 'ci': ci, 't_crit': t_crit, 'fix_smin': fix_smin,
        'Smin_fit': Smin_fit, 'Smax_fit': Smax_fit, 'Ca50_fit': Ca50_fit, 'n_fit': n_fit,
        'pCa50_fit': pCa50_fit, 'pCa50_ci': pCa50_ci,
        'r_squared': r_squared, 'rmse': rmse, 'speed_pred': speed_pred,
        'speed_at_pCa50': speed_at_pCa50, 'speed_at_pCa50_ci': speed_at_pCa50_ci,
    }


def _format_fit_block(label, pCa_data, speed_data, fit, normalized=False, errors=None):
    '''
    Render one file's fit results (parameters, goodness of fit, data table)
    as text, in the same format used by the single-file report. When
    normalized is True, the fit was run on 0-1 min-max-scaled speed data (see
    _normalize_curve), so speed-valued quantities are reported unitless
    instead of in nm/s.
    '''
    su = '' if normalized else ' nm/s'
    speed_header  = 'Speed (0-1)'  if normalized else 'Speed (nm/s)'
    fitted_header = 'Fitted (0-1)' if normalized else 'Fitted (nm/s)'

    lines = []
    lines.append(f"Hill Fit Results: {label}" + (" (normalized 0-1)" if normalized else ""))
    lines.append("=" * 60)
    lines.append("")
    lines.append("Fitted Parameters (95% confidence interval)")
    if fit['fix_smin']:
        lines.append(f"  Smin             = {fit['Smin_fit']:10.4f}{su} (fixed via -fixmin, not a free parameter)")
    else:
        lines.append(f"  Smin             = {fit['Smin_fit']:10.4f} +/- {fit['ci'][0]:.4f}{su}")
    lines.append(f"  Smax             = {fit['Smax_fit']:10.4f} +/- {fit['ci'][1]:.4f}{su}")
    lines.append(f"  Ca50             = {fit['Ca50_fit']:10.4e} +/- {fit['ci'][2]:.4e} M")
    lines.append(f"  pCa50            = {fit['pCa50_fit']:10.4f} +/- {fit['pCa50_ci']:.4f}")
    lines.append(f"  n (Hill coeff.)  = {fit['n_fit']:10.4f} +/- {fit['ci'][3]:.4f}")
    if fit['speed_at_pCa50_ci'] is not None:
        lines.append(f"  Speed at pCa50   = {fit['speed_at_pCa50']:10.4f} +/- {fit['speed_at_pCa50_ci']:.4f}{su}")
    else:
        lines.append(f"  Speed at pCa50   = {fit['speed_at_pCa50']:10.4f}{su} (95% CI not available)")
    lines.append("")
    lines.append("Goodness of Fit")
    lines.append(f"  R²   = {fit['r_squared']:.6f}")
    lines.append(f"  RMSE = {fit['rmse']:.4f}{su}")
    lines.append("")
    lines.append("Data Points (pCa averaged)")
    header = f"  {'pCa':>8}  {speed_header:>20}  {fitted_header:>20}"
    rule   = f"  {'-' * 8}  {'-' * 20}  {'-' * 20}"
    if errors is not None:
        lines.append(f"  Error bars: {errors['label']}")
        header += f"  {'Error (-)':>12}  {'Error (+)':>12}"
        rule   += f"  {'-' * 12}  {'-' * 12}"
        if errors['n'] is not None:
            header += f"  {'n':>4}"
            rule   += f"  {'-' * 4}"
    lines.append(header)
    lines.append(rule)
    for i, (p, s, sf) in enumerate(zip(pCa_data, speed_data, fit['speed_pred'])):
        row = f"  {p:8.4f}  {s:20.4f}  {sf:20.4f}"
        if errors is not None:
            for e in errors['bars'][:, i]:
                row += f"  {e:12.4f}" if np.isfinite(e) else f"  {'n/a':>12}"
            if errors['n'] is not None:
                row += f"  {errors['n'][i]:4d}"
        lines.append(row)
    return "\n".join(lines) + "\n"


def _fit_label(fit, prefix, normalized=False):
    '''
    Legend label for a fit line - the truncated filename label (see
    _short_label) followed by the pCa50/n/R²/max-speed/speed-at-pCa50
    summary. Data-point markers are plotted without a label (see callers) so
    they never show up in the legend.
    '''
    su = '' if normalized else ' nm/s'
    return (f'{prefix}: pCa50={fit["pCa50_fit"]:.2f}  n={fit["n_fit"]:.2f}  '
            f'R²={fit["r_squared"]:.4f}  Smax={fit["Smax_fit"]:.2f}{su}  '
            f'S(pCa50)={fit["speed_at_pCa50"]:.2f}{su}')


def _new_figure(aspect_ratio=None):
    '''
    Figure and axes for a Hill plot. aspect_ratio is the width/height of the
    plot box itself; its height stays about the same, so only the width of
    the plot changes and not the text size.
    '''
    if aspect_ratio is None:
        return plt.subplots(figsize=(6, 4))
    fig, ax = plt.subplots(figsize=(3.2 * aspect_ratio + 0.9, 4))
    ax.set_box_aspect(1.0 / aspect_ratio)
    return fig, ax


def _layout(legend, aspect_ratio=None):
    '''
    Fit the axes into the figure. With a custom aspect ratio the legend is
    left out of the calculation, as it can be wider than the plot and would
    squeeze it (the saved image is still expanded to include the legend).
    '''
    legend.set_in_layout(aspect_ratio is None)
    plt.tight_layout()
    legend.set_in_layout(True)


def _set_label_spacing(ax, x_step=None, y_step=None):
    '''
    Put an axis label at every multiple of x_step/y_step (None: automatic)
    '''
    for axis, limits, step, option in ((ax.xaxis, ax.get_xlim(), x_step, '-xt'),
                                       (ax.yaxis, ax.get_ylim(), y_step, '-yt')):
        if step is None:
            continue
        span = abs(limits[1] - limits[0])
        if span / step > 100:
            sys.exit(f"{option} {step:g} is too small: the axis spans {span:.4g}, giving over 100 labels")
        if step > span:
            print(f"Warning: {option} {step:g} is larger than the axis range ({span:.4g}), so it may have no labels")
        axis.set_major_locator(MultipleLocator(step))


def _applies_to(choice, curve):
    '''
    True if a style option ('1', '2', 'both' or None) covers curve '1' or '2'
    '''
    return choice in (curve, 'both')


def _plot_points(ax, pCa_data, speed_data, errors, color, open_circles=False):
    '''
    Draw the averaged data points, with error bars if there are any. Open
    circles are filled white and drawn on top, so that neither the fitted
    line nor the error bars show through them.
    '''
    style = dict(markerfacecolor='white', markeredgewidth=1.5, zorder=3) if open_circles else {}
    ax.plot(pCa_data, speed_data, 'o', color=color, markersize=6, **style)
    if errors is not None:
        ax.errorbar(pCa_data, speed_data, yerr=errors['bars'], fmt='none', ecolor=color,
                    elinewidth=1.2, capsize=3, capthick=1.2)


def _label_error_bars(ax, *all_errors):
    '''
    State in the legend what the error bars represent
    '''
    labels = list(dict.fromkeys(e['label'] for e in all_errors if e is not None))
    if labels:
        ax.plot([], [], ' ', label='Error bars: ' + ' / '.join(labels))


def run_hill_fit(data_file, speed_col='speed', pca_col='pCa', baseline_subtract=False, normalize=False, fix_smin=False,
                 error_bars=None, error_col=None, aspect_ratio=None,
                 dashed=None, open_circles=None, x_step=None, y_step=None):
    parent_dir  = os.path.dirname(os.path.abspath(data_file))
    csv_stem    = os.path.splitext(os.path.basename(data_file))[0]
    short_label = _short_label(csv_stem)
    suffix      = '_nl' if normalize else ''
    out_prefix  = os.path.join(parent_dir, short_label + suffix)

    # Normalization already zeroes the baseline (every curve's own minimum
    # becomes 0), so baseline subtraction would be redundant
    if normalize:
        baseline_subtract = False
    # Fixing Smin at 0 in the fit (-fixmin) only makes sense once the data's
    # own baseline has been re-centered around 0 too, so -fixmin implies -bs
    # even if -bs wasn't separately passed
    elif fix_smin:
        baseline_subtract = True

    pCa_data, speed_data, errors = _load_pca_speed(data_file, speed_col, pca_col, baseline_subtract,
                                                   error_bars, error_col)
    if normalize:
        speed_data, errors = _normalize_curve(speed_data, data_file, errors)
    fit = _fit_hill(pCa_data, speed_data, fix_smin=fix_smin)

    # ── Text output ────────────────────────────────────────────────────────────
    txt_file = out_prefix + '.txt'
    with open(txt_file, 'w') as f:
        f.write(_format_fit_block(os.path.basename(data_file), pCa_data, speed_data, fit, normalized=normalize, errors=errors))
    print(f"Results written to:  {txt_file}")

    # ── Plot ───────────────────────────────────────────────────────────────────
    pCa_smooth   = np.linspace(pCa_data.min(), pCa_data.max(), 500)
    speed_smooth = hill_func(pCa_smooth, *fit['popt'])

    fig, ax = _new_figure(aspect_ratio)
    _plot_points(ax, pCa_data, speed_data, errors, 'black', _applies_to(open_circles, '1'))
    ax.plot(pCa_smooth, speed_smooth, '--' if _applies_to(dashed, '1') else '-', color='red', linewidth=2,
            label=_fit_label(fit, prefix=short_label, normalized=normalize))
    _label_error_bars(ax, errors)
    ax.invert_xaxis()
    _set_label_spacing(ax, x_step, y_step)
    ax.set_xlabel('pCa')
    ax.set_ylabel('Normalized speed (0-1)' if normalize else 'Speed (nm/s)')
    ax.set_title(short_label + suffix)
    # Legend placed below the axes so it never narrows the plot area itself;
    # bbox_inches='tight' on savefig below expands the saved image's height
    # to include it rather than clipping it off
    legend = ax.legend(fontsize=8, loc='upper center', bbox_to_anchor=(0.5, -0.15), borderaxespad=0)
    _layout(legend, aspect_ratio)

    for ext in ('.pdf', '.png'):
        path = out_prefix + ext
        plt.savefig(path, dpi=150, bbox_inches='tight')
        print(f"Plot saved to:       {path}")
    plt.close()


def run_hill_fit_compare(data_file1, data_file2, speed_col='speed', pca_col='pCa',
                          speed_col2=None, pca_col2=None, baseline_subtract=False,
                          color1='black', color2='red', normalize=False, fix_smin=False,
                          error_bars=None, error_col=None, error_col2=None, aspect_ratio=None,
                          dashed=None, open_circles=None, x_step=None, y_step=None):
    '''
    Fit two pCa/speed data files independently and plot both fits on the same
    graph (data_file1 in color1, data_file2 in color2 - default black/red),
    writing a single text file with the same results block as the single-file
    report for each of the two files. When normalize is True, each file is
    min-max scaled to its own [0, 1] range (see _normalize_curve) before
    fitting, independently of the other file's range.
    '''
    speed_col2 = speed_col2 or speed_col
    pca_col2   = pca_col2 or pca_col
    error_col2 = error_col2 or error_col

    parent_dir1 = os.path.dirname(os.path.abspath(data_file1))
    stem1       = os.path.splitext(os.path.basename(data_file1))[0]
    stem2       = os.path.splitext(os.path.basename(data_file2))[0]
    short1      = _short_label(stem1)
    short2      = _short_label(stem2)
    suffix      = '_nl' if normalize else ''
    out_prefix  = os.path.join(parent_dir1, short1 + '_' + short2 + suffix)

    # Normalization already zeroes the baseline (every curve's own minimum
    # becomes 0), so baseline subtraction would be redundant
    if normalize:
        baseline_subtract = False
    # Fixing Smin at 0 in the fit (-fixmin) only makes sense once the data's
    # own baseline has been re-centered around 0 too, so -fixmin implies -bs
    # even if -bs wasn't separately passed
    elif fix_smin:
        baseline_subtract = True

    pCa1, speed1, errors1 = _load_pca_speed(data_file1, speed_col, pca_col, baseline_subtract,
                                              error_bars, error_col)
    pCa2, speed2, errors2 = _load_pca_speed(data_file2, speed_col2, pca_col2, baseline_subtract,
                                              error_bars, error_col2)

    if normalize:
        speed1, errors1 = _normalize_curve(speed1, data_file1, errors1)
        speed2, errors2 = _normalize_curve(speed2, data_file2, errors2)

    fit1 = _fit_hill(pCa1, speed1, fix_smin=fix_smin)
    fit2 = _fit_hill(pCa2, speed2, fix_smin=fix_smin)

    # ── Text output ────────────────────────────────────────────────────────────
    txt_file = out_prefix + '.txt'
    with open(txt_file, 'w') as f:
        f.write(_format_fit_block(os.path.basename(data_file1), pCa1, speed1, fit1, normalized=normalize, errors=errors1))
        f.write("\n\n")
        f.write(_format_fit_block(os.path.basename(data_file2), pCa2, speed2, fit2, normalized=normalize, errors=errors2))
    print(f"Results written to:  {txt_file}")

    # ── Plot ───────────────────────────────────────────────────────────────────
    pCa_smooth = np.linspace(min(pCa1.min(), pCa2.min()), max(pCa1.max(), pCa2.max()), 500)

    fig, ax = _new_figure(aspect_ratio)
    _plot_points(ax, pCa1, speed1, errors1, color1, _applies_to(open_circles, '1'))
    ax.plot(pCa_smooth, hill_func(pCa_smooth, *fit1['popt']), '--' if _applies_to(dashed, '1') else '-', color=color1, linewidth=2,
            label=_fit_label(fit1, prefix=short1, normalized=normalize))
    _plot_points(ax, pCa2, speed2, errors2, color2, _applies_to(open_circles, '2'))
    ax.plot(pCa_smooth, hill_func(pCa_smooth, *fit2['popt']), '--' if _applies_to(dashed, '2') else '-', color=color2, linewidth=2,
            label=_fit_label(fit2, prefix=short2, normalized=normalize))
    _label_error_bars(ax, errors1, errors2)
    ax.invert_xaxis()
    _set_label_spacing(ax, x_step, y_step)
    ax.set_xlabel('pCa')
    ax.set_ylabel('Normalized speed (0-1)' if normalize else 'Speed (nm/s)')
    ax.set_title(short1 + '_' + short2 + suffix)
    # Legend placed below the axes so it never narrows the plot area itself;
    # bbox_inches='tight' on savefig below expands the saved image's height
    # to include it rather than clipping it off
    legend = ax.legend(fontsize=8, loc='upper center', bbox_to_anchor=(0.5, -0.15), borderaxespad=0)
    _layout(legend, aspect_ratio)

    for ext in ('.pdf', '.png'):
        path = out_prefix + ext
        plt.savefig(path, dpi=150, bbox_inches='tight')
        print(f"Plot saved to:       {path}")
    plt.close()
