import os
import sys
import argparse
import warnings

from FAST import hill

def aspect_ratio(text):
    '''
    Parse a width:height ratio given as W:H (e.g. 4:3) or a number (e.g. 1.5)
    '''
    try:
        width, _, height = text.partition(':')
        ratio = float(width) / (float(height) if height else 1.0)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError(f"'{text}' is not a ratio like 4:3 or 1.5")
    if not 0.2 <= ratio <= 5:
        raise argparse.ArgumentTypeError('the ratio must be between 0.2 (1:5) and 5 (5:1)')
    return ratio

def label_spacing(text):
    '''
    Parse a distance between axis labels - any number above 0
    '''
    try:
        step = float(text)
    except ValueError:
        step = 0.0
    if not 0 < step < float('inf'):
        raise argparse.ArgumentTypeError(f"'{text}' is not a number above 0")
    return step

def main():
    warnings.filterwarnings("ignore")

    usage = ['%(prog)s -d [FILE]',
             '------------------------------------------------------------------------',
             'Hill: Hill equation fit for pCa vs. speed data',
             '',
             'Reads a CSV or Excel (.xlsx/.xls) file with "pCa" and "speed" columns.',
             'Duplicate pCa values are averaged before fitting.',
             'Outputs a goodness-of-fit text file and a plot (PDF + PNG),',
             'both named after the folder that contains the input file.',
             '',
             'Pass -d2 to fit and plot a second file on the same graph, each',
             'with its own independent fit (default: -d in black, -d2 in red).',
             '------------------------------------------------------------------------']

    parser = argparse.ArgumentParser(description='', usage='\n'.join(usage))
    parser.add_argument('-d',    help='CSV or Excel file with pCa and speed columns', required=True)
    parser.add_argument('-d2',   help='Optional second CSV or Excel file to fit and plot alongside -d', default=None)
    parser.add_argument('-c',    help='Name of the speed column for -d (Default: speed)', default='speed')
    parser.add_argument('-p',    help='Name of the pCa column for -d (Default: pCa)', default='pCa')
    parser.add_argument('-c2',   help='Name of the speed column for -d2 (Default: same as -c)', default=None)
    parser.add_argument('-p2',   help='Name of the pCa column for -d2 (Default: same as -p)', default=None)
    parser.add_argument('-col1', help='Line/marker color for -d when -d2 is also given (Default: black)', default='black')
    parser.add_argument('-col2', help='Line/marker color for -d2 (Default: red)', default='red')
    parser.add_argument('-bs', action='store_true', default=False,
                        help='Subtract pCa 9 mean speed as baseline so no-calcium speed = 0 (applies to -d2 as well when given; ignored if -nl is given)')
    parser.add_argument('-nl', action='store_true', default=False,
                        help='Normalize each curve to its own min/max speed (0-1 scale) before fitting/plotting - the minimum and maximum are taken per curve, not shared across -d/-d2. Ignores -bs. Output files get a "_nl" suffix')
    parser.add_argument('-fixmin', action='store_true', default=False,
                        help='Use pCa 9 as the zero baseline (implies -bs, even if -bs isn\'t separately given) and fix Smin at exactly 0 in the fit (a 3-parameter fit over Smax/Ca50/n) so the fitted curve passes through 0 there, instead of leaving Smin as a free parameter that only approximately reaches 0. Applies to -d2 as well when given.')
    error_group = parser.add_mutually_exclusive_group()
    error_group.add_argument('-eb', choices=list(hill.ERROR_BAR_LABELS), type=str.lower, default=None,
                        help='Add error bars computed from the rows sharing each pCa value: sd (standard deviation), sem (standard error of the mean), ci95 (95%% confidence interval of the mean) or range (minimum to maximum). Applies to -d2 as well when given (Default: no error bars)')
    error_group.add_argument('-ec', default=None,
                        help='Add error bars from a column of already-calculated values in -d, for files with one row per pCa')
    parser.add_argument('-ec2',  help='Name of the error column for -d2 (Default: same as -ec)', default=None)
    parser.add_argument('-ar', type=aspect_ratio, default=None,
                        help='Aspect ratio (width:height) of the plot box, as W:H or a number, e.g. 1:1, 4:3 or 1.5 (Default: the standard shape, about 1.6)')
    parser.add_argument('-dash', nargs='?', choices=['1', '2', 'both'], const='both', default=None,
                        help='Draw the fitted line dashed. With -d2, add 1 or 2 to do this only for -d or only for -d2 (Default: solid)')
    parser.add_argument('-open', nargs='?', choices=['1', '2', 'both'], const='both', default=None,
                        help='Draw the data points as open circles. With -d2, add 1 or 2 to do this only for -d or only for -d2 (Default: filled)')
    parser.add_argument('-xt', type=label_spacing, default=None,
                        help='Spacing between the labels on the X axis in pCa units, e.g. 0.5 (Default: automatic)')
    parser.add_argument('-yt', type=label_spacing, default=None,
                        help='Spacing between the labels on the Y axis in nm/s, e.g. 50, or on the 0-1 scale with -nl, e.g. 0.1 (Default: automatic)')
    args = parser.parse_args()
    if not args.d2 and '2' in (args.dash, args.open):
        parser.error('-dash 2 and -open 2 need a second file (-d2)')
    if args.ec2 and not args.ec:
        parser.error('-ec2 needs -ec')
    parser.print_help()

    if not os.path.isfile(args.d):
        sys.exit(f"\nFile not found: {args.d}")

    if args.nl and args.bs:
        print("Note: -bs is ignored because -nl was given (normalization already zeroes the baseline).")

    if args.d2:
        if not os.path.isfile(args.d2):
            sys.exit(f"\nFile not found: {args.d2}")
        hill.run_hill_fit_compare(args.d, args.d2, speed_col=args.c, pca_col=args.p,
                                   speed_col2=args.c2, pca_col2=args.p2,
                                   baseline_subtract=args.bs,
                                   color1=args.col1, color2=args.col2,
                                   normalize=args.nl, fix_smin=args.fixmin,
                                   error_bars=args.eb, error_col=args.ec, error_col2=args.ec2,
                                   aspect_ratio=args.ar,
                           dashed=args.dash, open_circles=args.open,
                           x_step=args.xt, y_step=args.yt)
    else:
        hill.run_hill_fit(args.d, speed_col=args.c, pca_col=args.p,
                           baseline_subtract=args.bs, normalize=args.nl, fix_smin=args.fixmin,
                           error_bars=args.eb, error_col=args.ec, aspect_ratio=args.ar,
                           dashed=args.dash, open_circles=args.open,
                           x_step=args.xt, y_step=args.yt)

if __name__ == "__main__":
    main()
