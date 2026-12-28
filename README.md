# Route Pacing Planner

A desktop tool for long trail races and runs. Give it a GPX route and some recent long runs and it
produces a split-by-split plan: time, pace, elapsed time and time of day at each checkpoint.
It works entirely on your own computer, with no account and no network.

**Prefer not to install anything?** [Use the web version](https://route-pacing-planner-web-based.streamlit.app). Uploaded files are processed on a hosting company's server, times of day are UK time, and runs aren't saved between visits.

## Installing on Windows

Download `RoutePacingPlanner-Setup-<version>.exe` from the
[releases page](https://github.com/0094994/route-pacing-planner/releases) and run it. It installs for
the current user only. It is not code-signed, so if Windows warns you, choose **More info**, then
**Run anyway**.

## Running it from source

It is built for Windows and also runs on Linux. It needs Python 3.10 or later.

Windows (PowerShell):

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e .
    .\.venv\Scripts\python.exe -m route_pacing_planner

Linux (Ubuntu):

    sudo apt install python3-venv python3-tk python3-gi gir1.2-ayatanaappindicator3-0.1
    python3 -m venv --system-site-packages .venv
    .venv/bin/pip install -e .
    .venv/bin/python -m route_pacing_planner

## Building the Windows installer

Needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`).
After the Windows steps above:

    powershell -ExecutionPolicy Bypass -File packaging\build.ps1
    powershell -ExecutionPolicy Bypass -File packaging\build-installer.ps1

The installer is written to `dist`. It installs for the current user only and needs no admin rights.
It is not code-signed, so Windows SmartScreen may warn before running it.

## Making a plan

1. **Open a GPX route** and choose how to split it: every so many km, at given distances, by leg
   lengths, at the file's waypoints, or at coordinates you type.
2. **Add recent runs** (`.fit`, `.tcx`, `.gpx` or a `.zip` holding one), or type in time, distance and
   climb.
3. Set a **start date and time**, the **heat**, and a **safety margin** if you want one.
4. Press **Make plan**. Click a segment to add a checkpoint stop. **Export CSV** saves the table.

Choose **km** or **miles** at the bottom of the Plan box. Miles also switches climb to feet, pace to
minutes per mile and fade to percent per mile, including in the CSV. The app remembers your choice.
On the command line, use `--units imperial`.

## Choosing your runs

The plan is only as good as the runs behind it. Aim for three recent runs of 32.2 km (20 miles) or
more, and use at least two if you can.

- **Leave out runs that something made a lot slower than a typical run for you**: injury, illness,
  not finishing, walking because of the heat, deep snow.
- **Think about long rests.** The app uses moving time, so a run with long or regular rests (a
  backyard ultra, for example) can make your pace look faster than you could hold without them.

Untick a run to leave it out without deleting it. If a run was warm, set its heat instead.

## Getting a GPX route

- **Ready-made:** the [courses folder](courses/) has some North of England routes with named waypoints.
  They are unofficial and for pace planning, not navigation: please read the notes there.

- **Race website:** many organisers publish one.
- **Strava:** open a route and choose *Export GPX*.
- **Garmin Connect:** open a course and export it as GPX.
- **Mapping tools** such as OS Maps or plotaroute can export a route you draw.

Choose an export that includes elevation. If a file has no heights, you can type the climb for each
segment.

## How times are worked out

- **Flat pace** comes from your runs. Climb counts as distance: 100 m up is the same effort as
  0.8 km on the flat. This follows **Naismith's rule** (1892), which trades height for distance.
- **Fade** slows you by 0.5% for each kilometre covered. The idea of adjusting a walking estimate for
  fitness and tiredness goes back to **Tranter's corrections** to Naismith. You can change the rate:
  0.5 suits most (0.8 per mile). Raise it if you usually slow badly late on; lower it if you hold your
  pace well. The list shows a rough figure for each run file of about 20 km or more. It is only a clue:
  stops, mud and heat all look like fade, and using it automatically made predictions worse.
- **Steep** segments (over 30 m of climb per km) carry an extra penalty of up to 10%.
- **Night**, between sunset and sunrise, slows you by 8%, rising with distance.
- **Heat** (Warm 8%, Hot 15%, Extreme 25%) applies between 12:00 and 17:00.

Night, heat and fade already present in your runs are taken out before your flat pace is worked out,
so they are not counted twice.

## How accurate is it?

**Treat the times as estimates.** In a check against one runner's past races (18 of them, 44 to
177 km), the typical miss was about 6%, and 14 were within 10%. The worst was 16%. That is one
person, so your results may differ.

It does not know about illness, the ground underfoot, weather other than the heat you choose, how
well you know the course, or how your race nutrition goes. Routes much longer than your longest run
are a rougher guess. Times of day use your computer's time zone.

## Privacy

Nothing is sent anywhere. Saved runs hold only date, distance, climb, time and the settings you
chose for them: no file paths and no GPS track.

## AI disclosure

The pacing method and the decisions about how the app behaves are mine, and I tested it with my own
runs. I used Claude Code to:

- check the predictions against my past races
- build the Windows installer
- run security and personal-data checks before publishing

## Licence

[MIT](LICENSE). The installer also includes the licences of the libraries it bundles.
