"""
Raphael_Calculatescript.py
--------------------------
Pilot scoring for the Missed Approach (T2): Raphael's Version (pre-ACS tolerances).
Raphael Soliman's segmentation (Cacluate_score.ipynb, kept in this folder): segment 3 split into 3a/3b,
segment 4 starts when the CDI is within 0.2 dot after 3,100 ft, holding legs from the TO/FROM flag and the
CDI, and the second pass over CVA scored as 5_COC. Scored with
Raphael's original (pre-ACS) tolerances: localizer 1 dot, glideslope 1/2 dot, heading +-5 deg in segment 2,
airspeed +-20 kt in segment 3a, CDI 1 dot in segment 4; Task 1: VOR radial within 1 dot.
Runnable on a local machine: the hand edits his notebook needed (P1 trimmed to one lap, an 899 ft row
inserted for P4/P12/P17/P20/P21, P23's TO/FROM flag) are replaced by rules, so every pilot is scored from the
unedited recorder files. See README.md.

Usage (from anywhere; with no arguments it reads everything from this version's folder):
    python Raphael_Calculatescript.py
        -> scores all 21 pilots and trims the raw gaze to this version's segments, writing to
           <this folder>/Rerun Output/ (the delivered files are never overwritten)
    Inputs it reads (defaults; each can be changed with an option, see --help):
        Scoring Inputs/Raw X-Plane Data/P##_T2.csv           recorded X-Plane data (unedited)
            PXX/PXX_T2_Trimmed_raw_Gazepoint/PXX_T2_gaze.csv     whole-session gaze (Gazepoint v7.2.0)
        Scoring Inputs/Gaze Time Sync/PXX_T2_time_sync.csv   recorder time -> Gazepoint time
    Writes: PXX_T2_output.csv (every row, with segment and score), Summary/, combined_T2scores*.csv,
            PXX/PXX_T2_score.csv and PXX/PXX_T2_Trimmed_raw_Gazepoint/.
    Needs Python 3 with numpy and pandas.

Notes carried over from the notebook:
    Certain data files require manual modification by the researcher. All original .csv files are stored in `/content/drive/MyDrive/Missed Approach/Datarefs/Original Data`. Some files in `/content/drive/MyDrive/Missed Approach Scoring/Datarefs` may be manually modified.

     Data files modified:
     - `P1_T2`: Manually trimmed as participant flew 2 laps on the hold
     - `P10_T1`: Flew far past the VOR without stop. Trimmed portion past the VOR
     - `P12_T2`, `P4_T2`, `P17_T2`, `P20_T2`, `P21_T2`: Participant(s) did not drop enough below the decision altitude during final approach, but flew well overall. The lowest altitude was set to 899 to get all segments.
     - `P23_T2`: At the start of section A of the hold, the pilot did not switch his course indicator soon enough, thus causing the 'pi1N1,flag' values to entirely show 2 (from indicator) during 5A. We manually changed some values in the 'pi1N1,flag' column during 5A to have a "to" indicator (value of 1).

     Other notes:
     - Unable to run analysis for `P6_T2` due to TypeError: '<' not supported between instances of 'int' and 'NoneType.' But this pilot has faield according to participant notes
"""

import argparse
import os
import csv
import math
import time
import traceback
import shutil
import datetime
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings('ignore')


# ===================== Dataref column names =====================
# --- Dataref Column Names ---
TIME_COL = 'missn,_time' # Total time since the flight got reset by something
ALT_MSL_COL = 'p-alt,ftMSL' # Indicated height (altitude), MSL, in feet, primary system, based on pilots barometric pressure input
IAS_COL = '_Vind,_kias' # Indicated airspeed in knots, pilot
HEADING_COL = 'hding,__mag' # Indicated magnetic heading, in degrees. Source: electric gyro. Side: Pilot
VVI_COL = '__VVI,__fpm' # Indicated vertical speed in feet per minute, pilot system
TURN_RATE_COL = 'turnrate,__deg' # Indicated rate-of-turn, in degrees deflection, for newer roll-augmented turn-indicators. Pilot side.
ROLL_COL = '_roll,__deg' # Indicated roll, in degrees, positive right. Source: electric gyro. Side: Pilot
NAV1_HDEF_COL = 'pilN1,h-def' # CDI lateral deflection in dots, nav1, pilot
NAV1_VDEF_COL = 'pilN1,v-def' # CDI vertical deflection in dots, nav1, pilot
NAV1_DME_COL = 'pilN1,dme-d' # Our distance in nautical miles from the beacon tuned in on nav1. override_navneedles
NAV1_FLAG_COL = 'pi1N1,flag' # Nav-To-From indication, nav1, pilot, 0 is flag, 1 is to, 2 is from
IS_PAUSED = 'is_paused' # Whether X-plane was paused (0 for not paused, 1 for paused)

VOR_TRACKING_COLS = [TIME_COL, ALT_MSL_COL, IAS_COL, NAV1_HDEF_COL, IS_PAUSED]
MISSED_APPROACH_COLS = [TIME_COL, ALT_MSL_COL, IAS_COL, HEADING_COL, VVI_COL, TURN_RATE_COL, ROLL_COL, NAV1_HDEF_COL, NAV1_VDEF_COL, NAV1_DME_COL, NAV1_FLAG_COL, IS_PAUSED]

# ===================== Segment detection: VOR tracking (Task 1) =====================
START_DIST_SEAL_BEACH = 18
END_DIST_SEAL_BEACH = 3

def detect_vor_tracking_segment(df):
    df = df.copy()
    df['segment'] = "Undetermined"

    for i, row in df.iterrows():
        if row[NAV1_DME_COL] <= START_DIST_SEAL_BEACH and row[NAV1_DME_COL] >= END_DIST_SEAL_BEACH:
            df.at[i, 'segment'] = "VOR_Tracking" # Task begins at 18 nm from Seal Beach. Ends at 3 nm

    df = df[df['segment'] != "Undetermined"]
    df = df.reset_index(drop=True)

    return df

# ===================== Segment detection: Missed approach (Task 2) =====================
# --- Constants and Definitions for detecting Missed Approach segments/sections ---
FINAL_APP_START_DME = 6.9 # Start criteria for segment 1. Begins at Glideslope Intercept at HILLZ (6.9 DME from Runway)​
FINAL_APP_END_ALT_MSL = 900 # End criteria for segment 1. Final approach: Descend to decision altitude (Ends at 900 MSL)
TRANSITION_END_ALT_MSL = 1200 # End criteria for segment 2. Transition to missed approach (Begins @900 ft MSL -> 1200 ft MSL)
CLIMB_INTERCEPT_END_ALT_MSL = 3100 # End criteria for segment 3. Climb to intercept segment (Ending at 3100 MSL)
NAV1_HORIZONTAL_DEF_MIN = 0.2 # End criteria for segment 3. Pilot must keep a minimal horizontal deflection when intercepting CVA 022 Radial (minimum limit 0.1)
FLYING_VOR_END_DME_CVA = 0.5 # End criteria for segment 4. Pilot must fly to CVA Vortac (End when minimum distance 0.5 nm)
HEADING_036_RADIAL = 36 # End criteria for section A (Segment 5). Heading is 036°

CLIMB_STATE_COL = 'reached_3100' # Added column: True once the pilot has reached 3100 ft in the missed approach climb

VERSION = 0 # Raphael's segmentation. Internal switch: the code paths for the other versions are kept but not used

# --- R-022 intercept (end of segment 3 / start of segment 4) ---
# The pilot has intercepted R-022 when NAV1 is tuned to CVA and they are within 3/4 scale of R-022 (FAA-S-ACS-8C
# IR.V.A.S6): read from the CDI when R-022 is selected on the course selector (022 or 202 +-5 deg), otherwise from
# the aircraft position (the CDI then shows a different course). Heading is not used: heading and ground track can
# differ (the study's clouds had turbulence, never measured), so the CDI is the measure (Anthony, Dec 2026).
# The ground track (from the aircraft position, so wind and turbulence are already in it) must also be inbound on
# R-022, 202 +-10 deg: without it, a pilot turning through R-022 close to CVA, where the 3/4-scale band is narrow,
# counts as established (P10 and P18). Without position data (P2) the heading stands in for the track.
NAV1_FREQ_COL = 'NAV_1,_freq' # NAV1 frequency (X-Plane Data Output), e.g. 11380 = 113.80 MHz
NAV1_OBS_COL = 'NAV_1,__OBS' # NAV1 course selector, degrees (X-Plane Data Output)
CVA_FREQ = 11380 # CVA VORTAC 113.80
R022_INBOUND_HEADING = 202
R022_RADIAL = 22
COURSE_SELECTOR_TOLERANCE = 5 # 030 (the approach course) is only 8 deg from 022, so 10 would let it through
CDI_THREE_QUARTER_SCALE = 1.875 # 3/4 of full scale (2.5 dots), ACS tracking tolerance
RADIAL_THREE_QUARTER_SCALE = 7.5 # 3/4 of the VOR's 10 deg full scale

def radial_from_cva(lat, lon): # Magnetic radial from CVA that the aircraft is on, degrees
    north = (lat - CVA_LAT) * 60
    east = (lon - CVA_LON) * 60 * np.cos(np.radians(CVA_LAT))
    true_bearing = np.degrees(np.arctan2(east, north))
    return (true_bearing - (HOLD_COURSE_TRUE - HEADING_036_RADIAL)) % 360 # R-036 measured at 040.3 deg true

INTERCEPT_CONFIRM_SEC = 30 # After the intercept the pilot must stay on R-022 ...
INTERCEPT_CONFIRM_SHARE = 0.75 # ... for at least this share of the next 30 s (rules out passing through R-022 in a turn)

def within_r022(row): # Within 3/4 scale of R-022
    freq = row.get(NAV1_FREQ_COL, np.nan)
    if not pd.isna(freq) and freq != CVA_FREQ:
        return False
    obs = row.get(NAV1_OBS_COL, np.nan)
    r022_selected = pd.isna(obs) or min(abs(heading_diff(obs, R022_RADIAL)), abs(heading_diff(obs, R022_INBOUND_HEADING))) <= COURSE_SELECTOR_TOLERANCE
    if r022_selected or pd.isna(row.get(LAT_COL, np.nan)):
        return abs(row[NAV1_HDEF_COL]) <= CDI_THREE_QUARTER_SCALE # CDI shows R-022 (or no position to check against)
    return abs(heading_diff(radial_from_cva(row[LAT_COL], row[LON_COL]), R022_RADIAL)) <= RADIAL_THREE_QUARTER_SCALE

INTERCEPT_TRACK_TOLERANCE = 10 # Ground track within +-10 deg of the R-022 inbound course (202)
TRACK_WINDOW_SEC = 5 # Ground track = direction of travel over the last 5 s
TRACK_MIN_NM = 0.02 # Below this distance moved, the track is undefined

def ground_track(df): # Magnetic ground track, degrees, from the position change over the last TRACK_WINDOW_SEC
    if LAT_COL not in df.columns or df[LAT_COL].isna().all():
        return df[HEADING_COL] # No position data (P2): heading stands in for the track
    t = df[TIME_COL].values
    lat = df[LAT_COL].values; lon = df[LON_COL].values
    j = np.clip(np.searchsorted(t, t - TRACK_WINDOW_SEC), 0, len(t) - 1)
    north = (lat - lat[j]) * 60
    east = (lon - lon[j]) * 60 * np.cos(np.radians(lat))
    true_track = np.degrees(np.arctan2(east, north))
    track = (true_track - (HOLD_COURSE_TRUE - HEADING_036_RADIAL)) % 360 # Same magnetic variation as radial_from_cva
    track[np.hypot(north, east) < TRACK_MIN_NM] = np.nan
    return pd.Series(track, index=df.index)

def intercepted_r022(row): # Within 3/4 scale of R-022 (the ground-track condition is applied in find_r022_intercepts)
    return within_r022(row)

def find_r022_intercepts(df):
    # True at rows where the intercept condition holds AND the pilot then stays within 3/4 scale of R-022
    # for at least 75% of the next 30 s. A pilot passing through R-022 in a turn is not an intercept.
    on_radial = df.apply(within_r022, axis=1)
    track = ground_track(df)
    onset = df.apply(intercepted_r022, axis=1) & (heading_diff(track, R022_INBOUND_HEADING).abs() <= INTERCEPT_TRACK_TOLERANCE)
    t = df[TIME_COL]
    confirmed = pd.Series(False, index=df.index)
    for i in df.index[onset.values]:
        window = on_radial[(t >= t[i]) & (t <= t[i] + INTERCEPT_CONFIRM_SEC)]
        confirmed[i] = window.mean() >= INTERCEPT_CONFIRM_SHARE
    return confirmed

# --- Modified Segment Detection Logic (State Machine Approach) ---
def detect_missed_approach_segment(df):
    df = df.copy()
    df["segment"] = "Undetermined"

    current_segment = 0 # Initially, not in a segment
    reached_3100 = False # Climb state: has the pilot reached 3100 ft since the missed approach climb began?
    df[CLIMB_STATE_COL] = False
    r022_intercept = find_r022_intercepts(df) if VERSION >= 1 else None

    # Pilots who go missed above the DA never drop below 900 ft. For them, segment 2 starts at the lowest
    # point of the approach, where the descent stops (replaces the hand-inserted 899 ft row in their data files).
    # Only applies if the pilot descended below 1200 ft, i.e. actually flew the approach down toward the DA.
    approach = df.loc[(df[NAV1_DME_COL] <= FINAL_APP_START_DME).idxmax():, ALT_MSL_COL]
    go_around_idx = None
    if not (approach < FINAL_APP_END_ALT_MSL).any() and approach.min() < TRANSITION_END_ALT_MSL:
        go_around_idx = approach.idxmin()

    for i, row in df.iterrows():
        if current_segment >= 3 and round(row[ALT_MSL_COL]) >= CLIMB_INTERCEPT_END_ALT_MSL:
            reached_3100 = True
        df.at[i, CLIMB_STATE_COL] = reached_3100

        if current_segment == 0:
            # 0. No segments yet
            if row[NAV1_DME_COL] <= FINAL_APP_START_DME: # 6.9
                # Pilot finally reaches 6.9 DME from runway, transition to segment 1 (Begin task)
                df.at[i, "segment"] = "1_Final_Approach"
                current_segment = 1

        elif current_segment == 1:
            # 1. Final Approach
            df.at[i, "segment"] = "1_Final_Approach"
            if row[ALT_MSL_COL] < FINAL_APP_END_ALT_MSL or i == go_around_idx:
                # As long as pilot is at least 900 ft. MSL, remain on segment 1
                # The moment pilot drops below 900 ft. (or reaches the lowest point, if they went missed above the DA), transition to segment 2
                df.at[i, "segment"] = "2_Transition_Missed"
                current_segment = 2

        elif current_segment == 2:
            # 2. Transition to Missed
            df.at[i, "segment"] = "2_Transition_Missed"
            if round(row[ALT_MSL_COL]) >= TRANSITION_END_ALT_MSL:
                # As long as pilot is below 1200 ft. MSL, remain on segment 2
                # When pilot reached at least 1200 ft. MSL, transition to segment 3
                df.at[i, "segment"] = "3a_Climb_to_Intercept" if VERSION == 0 else "3_Climb_to_Intercept"
                current_segment = 3

        elif current_segment == 3 and VERSION == 0:
            # Version 0 (original rules): 3a until 3100 ft, then 3b until the CDI is within 0.2 dot
            df.at[i, "segment"] = "3a_Climb_to_Intercept"
            if round(row[ALT_MSL_COL]) >= CLIMB_INTERCEPT_END_ALT_MSL:
                df.at[i, "segment"] = "3b_Climb_to_Intercept"
                current_segment = 3.5

        elif current_segment == 3.5:
            df.at[i, "segment"] = "3b_Climb_to_Intercept"
            if abs(row[NAV1_HDEF_COL]) <= NAV1_HORIZONTAL_DEF_MIN:
                df.at[i, "segment"] = "4_Flying_to_VOR"
                current_segment = 4

        elif current_segment == 3:
            # 3. Climb to Intercept: one segment from 1200 ft to the R-022 intercept ("climbing left turn to 3100 on
            # CVA VORTAC R-022"). The climb may continue into segment 4 and the hold; reaching 3100 ft only changes how
            # rows are scored (see CLIMB_STATE_COL), not the segment. Previously split into 3a (below 3100) and 3b.
            df.at[i, "segment"] = "3_Climb_to_Intercept"
            if r022_intercept[i]: # Previously: abs(row[NAV1_HDEF_COL]) <= NAV1_HORIZONTAL_DEF_MIN (0.2 dot)
                df.at[i, "segment"] = "4_Flying_to_VOR"
                current_segment = 4

        elif current_segment == 4:
            # Flying to VOR
            df.at[i, "segment"] = "4_Flying_to_VOR"
            if row[NAV1_FLAG_COL] == 0:
                # As long as pilot flag is not 0, remain on segment 4
                # When pilot is close enough to CVA, where flag is 0 (i.e. CVA is inteercepted), transition to segment 5
                df.at[i, "segment"] = "5_Holding" # Segment 5 (but not necessarily performing a section yet.. Pilot entered the cone of confusion)
                current_segment = 5

        # GOAL: Write code to indicate when pilot exits cone of confusion
        elif current_segment == 5:
            # 5. Cone of confusion (Pilot is right over the VOR)
            df.at[i, "segment"] = "5_Holding"

    if current_segment == 3 and VERSION >= 1:
        # Climbed past 1200 ft but never intercepted R-022 (e.g. flew to CVA on another radial, or NAV1 never tuned to CVA):
        # the published missed approach was not flown (ACS IR.VI.C.S5), so the flight is not completed and scores 0.
        print("  Never intercepted CVA R-022 (NAV1 on CVA, within 3/4 scale, ground track 202 +-10, and staying there): missed approach not completed.")

    df = df[df['segment'] != "Undetermined"] # Exclude parts that are undetermined
    df = df.reset_index(drop=True)

    df.to_csv('segments1-5.csv')

    return df

# During the missed approach, the pilot approaches the cone of confusion (i.e. when flying direclty above CVA VORTAC)
# The flag will become 0 in the cone of confusion, but will sometimes flucuate between 1 and 2
LAP_MIN_SEC = 60 # A lap of the hold is a run of steady TO/FROM flag lasting at least this long

def detect_cone_of_confusion(df):
    df = df.copy()
    holding = df[df["segment"] == "5_Holding"]

    # Pilots who keep holding after one lap: if a second long run of steady TO/FROM flag begins, the pilot has
    # started a second lap, so the data is cut there (replaces the hand trim of P1_T2, who flew 2 laps).
    runs = [] # (first index, last index) of each run of flag 1 or 2
    for i, row in holding.iterrows():
        if row[NAV1_FLAG_COL] in [1, 2]:
            if runs and runs[-1][1] == i - 1:
                runs[-1][1] = i
            else:
                runs.append([i, i])
    laps = [r for r in runs if holding.at[r[1], TIME_COL] - holding.at[r[0], TIME_COL] >= LAP_MIN_SEC]
    if len(laps) > 1:
        df = df.loc[:laps[1][0] - 1]
        holding = df[df["segment"] == "5_Holding"]

    # Track the longest start and end sequence of consecutive 1 (to) and 2 (from) flags
    max_len = 0
    max_start = None
    max_end = None

    start = None
    end = None

    for i, row in holding.iterrows():
        if row[NAV1_FLAG_COL] in [1, 2]:
            if start is None:
                start = i
        elif row[NAV1_FLAG_COL] == 0: # End sequence of consecutive 1s and 2s
            if start is not None:
                end = i - 1
                length = end - start + 1
                if length > max_len:
                    max_len = length
                    max_start = start
                    max_end = end
                start = None

    # Catch if the sequence ends at the last index
    # (i.e. in case if pilot never enters CVA VORTAC for the second time after the lap)
    if start is not None:
        end = holding.index[-1]
        length = end - start + 1
        if length > max_len:
            max_len = length
            max_start = start
            max_end = end

    # # Edge case: If the longest consecutive sequence of 1s and 2s streches til the end of the dataframe
    # # (i.e. end has not been assigned yet)
    # if start > end:
    #     print('CASE DETECTED')
    #     max_end = len(df) - 1

    # Update original dataframes
    # (Any rows outisde of max_start and max_end indices get assigned as cone of confusion
    if max_start is None: # No steady TO/FROM flag anywhere in segment 5 (P6): no cone of confusion
        return df
    for i, row in holding.iterrows():
        if i < max_start or i > max_end:
            df.at[i, "segment"] = "5_COC"

    return df

# Get the rows that are currently 5_Holding and break them down into sections A, B, C, D.
# Leg boundaries use heading and position (and the CDI for leg D), not the TO/FROM flag:
#   A ends / B starts: rollout within +-10 deg of 036, or abeam CVA from position, whichever is later
#                      ("Outbound leg timing begins over/abeam the fix, whichever occurs later", AIM 5-3-8;
#                      without position data, the rollout, per the AIM's fallback).
#   B ends / C starts: last moment within +-10 deg of 036 before the turn inbound (the turn is confirmed once
#                      the heading is 30 deg right of 036).
#   C ends / D starts: first moment after B ends that the pilot is established inbound: CDI within half
#                      scale (1.25 of 2.5). This is the ICAO definition of established on the inbound track after a
#                      course reversal (half full-scale deflection, PANS-OPS Doc 8168 Vol I, I-4-3-3.3.4; Anthony,
#                      Dec 2026). Heading and track are not used: leg D is only searched for after leg B ends, so the
#                      turn inbound is the intercept. Segment 4 adds a ground-track check because it is searched over
#                      the whole climb, and pilots who turned through R-022 near CVA would otherwise count as
#                      established (P10, P18).
#   D ends:            end of the hold, back over CVA (unchanged).
# The +-10 deg threshold is the ACS holding heading tolerance (IR.III.B.S4), the same one used to score B and D.
HOLD_HEADING_TOLERANCE = 10
HEADING_216_INBOUND = 216
TURN_INBOUND_CONFIRM = 30 # Degrees right of 036 that confirm the turn inbound has started
CDI_HALF_SCALE = 1.25 # Half of full scale (2.5 dots): established on the inbound course

def heading_diff(heading, target): # Signed difference in degrees, -180 to 180 (handles the wrap past north)
    return (heading - target + 180) % 360 - 180

def detect_holding_sections_original(df):
    # Versions 0 and 1: the notebook's holding legs (TO/FROM flag and CDI triggers)
    df = df.copy()
    holding = df[df["segment"] == "5_Holding"]

    current_section = "a"
    seen_to = False # Flag has shown TO (1) during section A
    passed_abeam = False # Flag switched from TO to FROM (2) before the pilot rolled out on 036

    for i, row in holding.iterrows():
        if current_section == "a":
            df.at[i, "segment"] = "5_A_Holding"
            if row[NAV1_FLAG_COL] == 1:
                seen_to = True
            elif row[NAV1_FLAG_COL] == 2 and seen_to:
                passed_abeam = True
            # If the pilot is already abeam (flag on FROM) before reaching 036, end A on the heading alone
            # (replaces the hand-edited flag values in P23_T2, whose course selector stayed on 022).
            if (abs(row[HEADING_COL] - HEADING_036_RADIAL) <= 1) and (row[NAV1_FLAG_COL] == 1 or passed_abeam): # 036 radial and flag 1
                # Section A ends when pilot heading is around 36 degrees and is abeam the VOR
                df.at[i, "segment"] = "5_B_Holding"
                current_section = "b"

        elif current_section == "b":
            df.at[i, "segment"] = "5_B_Holding"
            if row[HEADING_COL] >= HEADING_036_RADIAL + 30: # Right hand turn to intercept
                df.at[i, "segment"] = "5_C_Holding"
                current_section = "c"

        elif current_section == "c":
            df.at[i, "segment"] = "5_C_Holding"
            if abs(row[NAV1_HDEF_COL]) <= NAV1_HORIZONTAL_DEF_MIN: # Ends when aircraft intercepts the 036° radial inbound
                df.at[i, "segment"] = "5_D_Holding"
                current_section = "d"

        elif current_section == "d":
            # The rest is just section D, until reaching the next cone of confusion
            df.at[i, "segment"] = "5_D_Holding"

    return df

def detect_holding_sections(df):
    # Version 2: heading/abeam holding legs (see the notes above)
    if VERSION < 2:
        return detect_holding_sections_original(df)
    df = df.copy()
    holding = df[df["segment"] == "5_Holding"]
    if holding.empty:
        return df
    idx = holding.index
    off_out = heading_diff(holding[HEADING_COL], HEADING_036_RADIAL)
    on_out = off_out.abs() <= HOLD_HEADING_TOLERANCE

    df.loc[idx, "segment"] = "5_A_Holding"
    if not on_out.any():
        return df # Never rolled out on the outbound heading: all of the hold stays section A

    # A ends / B starts
    b_start = idx[on_out][0] # Rollout on the outbound heading
    if LAT_COL in holding.columns and holding[LAT_COL].notna().all():
        along = pd.Series(to_hold_frame(holding[LAT_COL].values, holding[LON_COL].values)[:, 0], index=idx)
        abeam = idx[(along >= 0) & (along.shift(1) < 0)] # Crossing the line through CVA perpendicular to R-036
        if len(abeam):
            b_start = max(b_start, abeam[0])

    # B ends / C starts
    turning = idx[(idx > b_start) & (off_out >= TURN_INBOUND_CONFIRM).values]
    if len(turning) == 0:
        df.loc[idx[idx >= b_start], "segment"] = "5_B_Holding"
        return df
    b_end = idx[(idx >= b_start) & (idx < turning[0]) & on_out.values][-1]
    df.loc[idx[(idx >= b_start) & (idx <= b_end)], "segment"] = "5_B_Holding"

    # C ends / D starts: established inbound (CDI within half scale)
    established = idx[(idx > b_end) & (holding[NAV1_HDEF_COL].abs() <= CDI_HALF_SCALE).values]
    d_start = established[0] if len(established) else idx[-1] + 1
    df.loc[idx[(idx > b_end) & (idx < d_start)], "segment"] = "5_C_Holding"
    df.loc[idx[idx >= d_start], "segment"] = "5_D_Holding"
    return df

def end_after_leg_d(df):
    # Versions 1-2: the flight ends when leg D ends. The pilot's second pass over CVA (the cone of confusion
    # after leg D) is not part of the task, so those rows are dropped (they were scored as 5_COC before).
    d_rows = df.index[df["segment"] == "5_D_Holding"]
    if VERSION < 1 or len(d_rows) == 0:
        return df
    return df.loc[:d_rows[-1]]

# ===================== Scoring: VOR tracking =====================
def tolerance_score(value, target, tolerance): # Should only range between 0 and 1
    deviation = abs(value - target)
    score = 1 - (deviation / tolerance)
    score = 0 if score <= 0 else score
    return score

# ----- Constants to score VOR tracking -----
VOR_ALTITUDE_MAINTAIN = 6000
VOR_SPEED_MAINTAIN = 90
VOR_DEFLECTION = 0

def score_VOR(df):
    df = df.copy()
    df['score'] = 0.0 # Create new column

    for i, row in df.iterrows():
        total = 0
        if row['segment'] == 'VOR_Tracking':
            total += tolerance_score(row[ALT_MSL_COL], VOR_ALTITUDE_MAINTAIN, 100) # Altitude 6000 +- 100 ft.
            total += tolerance_score(row[IAS_COL], VOR_SPEED_MAINTAIN, 10) # Speed 90 +- 10 kts.
            # OLD: 1 dot. Same issue as Task 2: the design cites IR.V.A.S6, which allows 3/4 scale.
            # total += tolerance_score(row[NAV1_HDEF_COL], VOR_DEFLECTION, 1) # Radial deflection within 1 dot on HSI
            # NEW: 3/4 * 2.5 = 1.875 dots (FAA-S-ACS-8C IR.V.A.S6).
            total += tolerance_score(row[NAV1_HDEF_COL], VOR_DEFLECTION, 1) # PRE-ACS: Radial deflection within 1 dot on HSI
            df.at[i, 'score'] = total / 3 # Average

    return df

# ===================== Scoring: Missed approach =====================
# ----- Constants to score Missed Approach -----
SEG_1_H_SPEED_MAINTAIN = 90
SEG_1_V_SPEED_MAINTAIN = -1000
SEG_2_HEADING = 30
SEG_3A_H_SPEED_MAINTAIN = 74
SEG_3B_H_SPEED_MAINTAIN = 90
SEG_3B_ALT_MAINTAIN = 3100
SEG_4_ALTITUDE_MAINTAIN = 3100
SEG_4_HEADING = 202
SEG_4_H_SPEED_MAINTAIN = 90
SEG_5_ALTITUDE_MAINTAIN = 3100
SEG_5_H_SPEED_MAINTAIN = 90
SEG_5_A_TURNRATE = 23.5
SEG_5_B_HEADING = 36
SEG_5_C_TIME_SEC = 60
SEG_5_D_HEADING = 216

def altitude_and_speed(row, level_altitude, level_speed):
    # Until the pilot first reaches 3100 ft they may still be climbing, along R-022 and in the hold
    # ("continue climb-in-hold to 3100"): score the climb (74 kt +-10, positive vertical speed) instead of
    # altitude and level speed (the climb criteria of segment 3). After 3100 ft: altitude +-100 ft and speed +-10 kt.
    if CLIMB_STATE_COL in row and not row[CLIMB_STATE_COL]:
        return tolerance_score(row[IAS_COL], SEG_3A_H_SPEED_MAINTAIN, 20) + (1.0 if row[VVI_COL] > 0 else 0.0) # PRE-ACS: 74 kt +- 20
    return tolerance_score(row[ALT_MSL_COL], level_altitude, 100) + tolerance_score(row[IAS_COL], level_speed, 10)

def score_missed_approach(df):
    df = df.copy()
    df['score'] = 0.0 # Create new column

    for i, row in df.iterrows():
        if row['segment'] == '1_Final_Approach':
            total = 0.0
            # OLD: 1 dot. The design specified 'within one dot', but the ACS element it cites
            # allows 3/4-scale deflection, and full scale is 2.5 dots.
            # total += tolerance_score(row[NAV1_HDEF_COL], 0, 1) # Localizer Deflection within one dot
            # NEW: 3/4 * 2.5 = 1.875 dots (FAA-S-ACS-8C IR.VI.B.S12).
            total += tolerance_score(row[NAV1_HDEF_COL], 0, 1) # PRE-ACS: Localizer Deflection within one dot
            # OLD: 0.5 dots. 'One-half scale' means half of full-scale deflection, i.e. 1.25 dots,
            # so 0.5 was tighter still. IR.VI.B.S12 sets 3/4 scale for BOTH needles in one sentence.
            # total += tolerance_score(row[NAV1_VDEF_COL], 0, 0.5) # Glideslope Deflection within one-half scale
            # NEW: 3/4 * 2.5 = 1.875 dots (FAA-S-ACS-8C IR.VI.B.S12).
            total += tolerance_score(row[NAV1_VDEF_COL], 0, 0.5) # PRE-ACS: Glideslope Deflection within 0.5 dot
            total += tolerance_score(row[IAS_COL], SEG_1_H_SPEED_MAINTAIN, 10) # Airspeed 90 Knots +- 10
            total += 1.0 if row[VVI_COL] >= SEG_1_V_SPEED_MAINTAIN else 0.0 # Vertical speed >= -1000
            df.at[i, 'score'] = total / 4

        elif row['segment'] == '2_Transition_Missed':
            total = 0.0
            # OLD: +-5 degrees.
            # total += tolerance_score(row[HEADING_COL], SEG_2_HEADING, 5) # Heading 030° +- 5°
            # NEW: +-10 degrees (FAA-S-ACS-8C IR.VI.C.S7).
            total += tolerance_score(row[HEADING_COL], SEG_2_HEADING, 5) # PRE-ACS: Heading 030° +- 5°
            total += 1.0 if row[VVI_COL] > 0 else 0.0 # Vertical Speed > 0 fpm
            df.at[i, 'score'] = total / 2

        elif row['segment'].startswith('3'): # 3_Climb_to_Intercept (versions 1-2) or 3a/3b (version 0)
            total = 0.0
            # Climbing (until first reaching 3100 ft): airspeed 74kts +- 10 (FAA-S-ACS-8C IR.VI.C.S3), vertical speed > 0 fpm.
            # (OLD: +-20 kt. The study design deck specifies +-10 here, so this appears to be a transcription error.)
            # After reaching 3100 ft: airspeed 90kts +- 10, altitude 3100 ft MSL +- 100.
            total += altitude_and_speed(row, SEG_3B_ALT_MAINTAIN, SEG_3B_H_SPEED_MAINTAIN)
            df.at[i, 'score'] = total / 2

        elif row['segment'] == '4_Flying_to_VOR':
            total = 0.0
            total += altitude_and_speed(row, SEG_4_ALTITUDE_MAINTAIN, SEG_4_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb, if still climbing)
            # total += tolerance_score(row[HEADING_COL], SEG_4_HEADING, 10) # Heading 202° +- 5°
            # OLD: 1 dot.
            # total += tolerance_score(row[NAV1_HDEF_COL], 0, 1) # Localizer Deflection within one dot
            # NEW: 3/4 * 2.5 = 1.875 dots (FAA-S-ACS-8C IR.V.A.S6).
            total += tolerance_score(row[NAV1_HDEF_COL], 0, 1) # PRE-ACS: Localizer Deflection within one dot
            df.at[i, 'score'] = total / 3

        elif row['segment'] == '5_COC':
            total = 0.0
            total += altitude_and_speed(row, SEG_5_ALTITUDE_MAINTAIN, SEG_5_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb-in-hold)
            df.at[i, 'score'] = total / 2

        elif row['segment'] == '5_A_Holding':
            total = 0.0
            total += altitude_and_speed(row, SEG_5_ALTITUDE_MAINTAIN, SEG_5_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb-in-hold)
            # total += tolerance_score(row[TURN_RATE_COL], SEG_5_A_TURNRATE, 10) # Rate of turn 23.5° (TODO: Raphael is to find out what units is this ref using?)
            df.at[i, 'score'] = total / 2

        elif row['segment'] == '5_B_Holding':
            total = 0.0
            total += altitude_and_speed(row, SEG_5_ALTITUDE_MAINTAIN, SEG_5_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb-in-hold)
            total += tolerance_score(row[HEADING_COL], SEG_5_B_HEADING, 10) # Heading 036° +- 10
            df.at[i, 'score'] = total / 3

        elif row['segment'] == '5_C_Holding':
            total = 0.0
            total += altitude_and_speed(row, SEG_5_ALTITUDE_MAINTAIN, SEG_5_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb-in-hold)
            # total += tolerance_score(row[TURN_RATE_COL], SEG_5_A_TURNRATE, 10) # Rate of turn 23.5° (TODO: Raphael is to find out what units is this ref using?)
            df.at[i, 'score'] = total / 2

        elif row['segment'] == '5_D_Holding':
            total = 0.0
            total += altitude_and_speed(row, SEG_5_ALTITUDE_MAINTAIN, SEG_5_H_SPEED_MAINTAIN) # Altitude 3,100ft +- 100, airspeed 90 Kts +- 10 (or climb-in-hold)
            total += tolerance_score(row[HEADING_COL], SEG_5_D_HEADING, 10) # Heading 216° +- 10
            df.at[i, 'score'] = total / 3

    return df

# ===================== Protected airspace (FAA Order 8260.3G) =====================
# ----- Protected airspace for the missed approach hold (FAA Order 8260.3G, Chapter 16) -----
# The KCWI ILS RWY 3 missed approach says "continue climb-in-hold to 3100", so the hold is evaluated
# with the 310 KIAS climb-in-hold pattern (16-7-1, 16-7-2.b): Table 16-7-1, 4000 ft row, 0-14.9 NM
# fix-to-NAVAID column -> pattern 12. Dimensions in NM from Table 16-6-1; construction from 16-6-2.
from matplotlib.path import Path

CVA_LAT, CVA_LON = 41.7085, -90.4834   # CVA VORTAC, located from the recorded DME distances
HOLD_COURSE_TRUE = 40.3                # CVA R-036 measured in true degrees (outbound direction)
LAT_COL = '__lat,__deg'
LON_COL = '__lon,__deg'
PATTERN_12 = {'A-L': 8.7, 'L-M': 7.8, 'M-G': 11.7, 'L-I': 6.5, 'M-H': 6.5, 'M-E': 10.2, 'A-B': 3.1, 'G-F': 3.1}

def _arc(center, radius, start, end, ccw, n=90):
    a0 = np.arctan2(start[1] - center[1], start[0] - center[0])
    a1 = np.arctan2(end[1] - center[1], end[0] - center[0])
    if ccw and a1 <= a0: a1 += 2 * np.pi
    if not ccw and a1 >= a0: a1 -= 2 * np.pi
    t = np.linspace(a0, a1, n)
    return np.c_[center[0] + radius * np.cos(t), center[1] + radius * np.sin(t)]

def _circle_intersections(p1, p2, r):
    # Centres of the two circles of radius r through p1 and p2
    p1, p2 = np.array(p1), np.array(p2)
    mid = (p1 + p2) / 2; d = np.linalg.norm(p2 - p1); h = np.sqrt(max(r**2 - (d / 2)**2, 0))
    perp = np.array([-(p2 - p1)[1], (p2 - p1)[0]]) / d
    return mid + h * perp, mid - h * perp

def build_pattern(dims):
    # Right-hand primary area in a local frame: x = NM along the outbound course from the fix (L),
    # y = NM toward the holding side. Follows the construction sequence in 8260.3G 16-6-2.
    A = (-dims['A-L'], 0.0); M = (dims['L-M'], 0.0); G = (dims['L-M'] + dims['M-G'], 0.0)
    B = (A[0], dims['A-B']); F = (G[0], dims['G-F']); E = (M[0], dims['M-E'])
    H = (M[0], -dims['M-H']); I = (0.0, -dims['L-I'])
    r1 = np.hypot(*B)                                   # compass set to L-B
    dE = np.hypot(*E); phi = np.arctan2(E[1], E[0]); alpha = np.arccos(r1 / dE)
    tangents = [(r1 * np.cos(phi + s * alpha), r1 * np.sin(phi + s * alpha)) for s in (1, -1)]
    C = max(tangents, key=lambda p: p[1])               # tangency point of line E-C with the B-C arc
    q_bi = min(_circle_intersections(B, I, r1), key=lambda p: -p[0])   # centre for arc B-I (inner side)
    r2 = np.hypot(F[0] - M[0], F[1] - M[1])             # compass set to F-M
    q_hf = min(_circle_intersections(H, F, r2), key=lambda p: p[0])    # centres on the inner side
    q_fe = min(_circle_intersections(F, E, r2), key=lambda p: p[0])
    pts = np.vstack([[I], [H],
                     _arc(q_hf, r2, H, F, ccw=True), _arc(q_fe, r2, F, E, ccw=True),
                     [C], _arc((0, 0), r1, C, B, ccw=True), _arc(q_bi, r1, B, I, ccw=True)])
    return Path(pts)

PATTERN_12_PATH = build_pattern(PATTERN_12)

def to_hold_frame(lat, lon):
    # Lat/lon -> NM in the hold frame (x along the outbound course, y toward the holding side, NW)
    north = (np.asarray(lat) - CVA_LAT) * 60
    east = (np.asarray(lon) - CVA_LON) * 60 * np.cos(np.radians(CVA_LAT))
    c = np.radians(HOLD_COURSE_TRUE)
    x = east * np.sin(c) + north * np.cos(c)
    y = -east * np.cos(c) + north * np.sin(c)          # left of the outbound course = holding side
    return np.c_[x, y]

def add_position(df, data_output_path):
    # Copy lat/lon, NAV1 frequency and NAV1 course selector into the scoring data from X-Plane's Data Output file
    # (P##_T2.txt), matched on mission time. Not needed once xplaneUdpData.py records these columns directly.
    needed = [c for c in (LAT_COL, LON_COL, NAV1_FREQ_COL, NAV1_OBS_COL, THROTTLE_COL) if c not in df.columns]
    if not needed:
        return df
    if data_output_path is None:
        return df
    if not os.path.exists(data_output_path):
        print(f"  No X-Plane Data Output for this flight ({data_output_path}); position and NAV1 settings unavailable.")
        return df
    if data_output_path.endswith('.csv'): # PXX/PXX_T2_DataOutput.csv: the .txt converted to CSV (same values)
        raw = pd.read_csv(data_output_path, low_memory=False)
    else:
        raw = pd.read_csv(data_output_path, sep='|', skiprows=1, skipinitialspace=True, low_memory=False)
    raw.columns = [c.strip() for c in raw.columns]
    needed = [c for c in needed if c in raw.columns]
    raw = raw[[TIME_COL] + needed].apply(pd.to_numeric, errors='coerce').dropna().sort_values(TIME_COL)
    df = df.copy()
    idx = np.clip(np.searchsorted(raw[TIME_COL].values, df[TIME_COL].values), 0, len(raw) - 1)
    for col in needed:
        df[col] = raw[col].values[idx]
    return df

def check_protected_airspace(df):
    # Returns (inside, seconds_outside, farthest_NM_outside) for the holding rows (segment 5).
    # inside is None when the flight has no hold or no position data.
    hold = df[df['segment'].str.startswith('5_')]
    if hold.empty or LAT_COL not in hold.columns:
        return None, np.nan, np.nan
    xy = to_hold_frame(hold[LAT_COL].values, hold[LON_COL].values)
    outside = ~PATTERN_12_PATH.contains_points(xy)
    if not outside.any():
        return True, 0.0, 0.0
    verts = PATTERN_12_PATH.vertices
    seg_a, seg_b = verts[:-1], verts[1:]
    keep = np.linalg.norm(seg_b - seg_a, axis=1) > 0     # skip zero-length edges where arcs meet
    seg_a, seg_b = seg_a[keep], seg_b[keep]
    def dist_to_edge(p):
        ab = seg_b - seg_a; t = np.clip(((p - seg_a) * ab).sum(1) / (ab * ab).sum(1), 0, 1)
        return np.min(np.linalg.norm(seg_a + t[:, None] * ab - p, axis=1))
    t_out = hold['sys_unix_time'].values
    seconds = np.sum(np.diff(t_out)[outside[:-1]]) / 1000
    return False, seconds, max(dist_to_edge(p) for p in xy[outside])

# ===================== Decision altitude: go-around power (report only) =====================
# Anthony's recommendation: judge the go-around by when the pilot applied power, not by how far the
# airplane sank. Ideal = throttle at or above the DA; late = throttle applied at any altitude below the DA.
# The recorder has no throttle column, but the C172's fixed-pitch propeller makes engine RPM follow the
# throttle (checked against X-Plane's throttle handle: RPM rises within ~0.7 s of the throttle).
# This is reported in <out-dir>/Summary/<pilot>_decision_altitude.csv and does not change any score.
ENGINE_RPM_COL = 'engn1,__rpm' # Engine speed, revolutions per minute
THROTTLE_COL = 'thro1,handl' # Throttle lever, 0 = idle, 1 = full (X-Plane Data Output; recorded directly from Nov 2026)
DECISION_ALTITUDE_MSL = 900 # S-ILS 3 DA, KCWI ILS or LOC RWY 3

def detect_go_around_power(df):
    df = df[df["segment"].isin(["1_Final_Approach", "2_Transition_Missed", "3_Climb_to_Intercept", "3a_Climb_to_Intercept"])]
    result = {"lowest_alt_ft": np.nan, "went_below_DA": False, "power_push_alt_ft": np.nan,
              "power_push_s_after_DA": np.nan, "full_power_alt_ft": np.nan, "full_power_s_after_DA": np.nan, "late": np.nan}
    if df.empty or df[ENGINE_RPM_COL].max() <= 0:
        return result

    t = df[TIME_COL].to_numpy(); alt = df[ALT_MSL_COL].to_numpy(); rpm = df[ENGINE_RPM_COL].to_numpy()
    low = np.argmin(alt) # Bottom of the approach / go-around
    result["lowest_alt_ft"] = alt[low]
    if alt[low] > DECISION_ALTITUDE_MSL + 300: # Never flew the approach down near the DA: timing does not apply
        return result

    # Full power: first time RPM reaches 95% of the go-around maximum (within 60 s of the bottom) and stays there
    win = np.where(np.abs(t - t[low]) <= 60)[0]
    top = rpm[win].max()
    full = [i for i in win if rpm[i] >= 0.95 * top and rpm[(t >= t[i]) & (t <= t[i] + 5)].mean() >= 0.93 * top]
    if not full:
        return result
    i_full = full[0]

    # Power push: start of the final rise to full power (last quiet RPM in the 20 s before full power)
    rise = np.where((t >= t[i_full] - 20) & (t <= t[i_full]))[0]
    quiet = rise[rpm[rise] <= rpm[rise].min() + 75]
    i_push = min(quiet[-1] + 1, i_full)

    below = np.where(alt < DECISION_ALTITUDE_MSL)[0]
    result["went_below_DA"] = len(below) > 0
    result["power_push_alt_ft"] = alt[i_push]
    result["full_power_alt_ft"] = alt[i_full]
    if len(below):
        t_da = t[below[0]] # First time below the DA
        result["power_push_s_after_DA"] = t[i_push] - t_da
        result["full_power_s_after_DA"] = t[i_full] - t_da
        result["late"] = bool(t[i_push] > t_da) # Any power push below the DA counts as late
    else:
        result["late"] = False # Went missed above the DA

    # Same timing from the throttle lever, when available (report only; the RPM result above is unchanged).
    # Push = first moment the lever has moved 10% of the way from its approach setting to its go-around maximum.
    if THROTTLE_COL in df.columns and df[THROTTLE_COL].notna().all():
        lev = df[THROTTLE_COL].to_numpy()
        top = lev[win].max()
        full = [i for i in win if lev[i] >= 0.95 * top and lev[(t >= t[i]) & (t <= t[i] + 5)].mean() >= 0.93 * top]
        if full:
            rise = np.where((t >= t[full[0]] - 20) & (t <= t[full[0]]))[0]
            base = lev[rise].min()
            quiet = rise[lev[rise] <= base + 0.10 * (top - base)]
            i_lev = min(quiet[-1] + 1, full[0])
            result["lever_push_alt_ft"] = alt[i_lev]
            result["lever_max"] = top
            if len(below):
                result["lever_push_s_after_DA"] = t[i_lev] - t[below[0]]
                result["lever_late"] = bool(t[i_lev] > t[below[0]])
            else:
                result["lever_late"] = False
    return result


# ===================== Holding / go-around report (not graded) =====================
# Leg durations and turn rates are REPORTED only; they do not change any score.
#   Duration: mission time from the first to the last row of the leg (paused time excluded).
#   Turn rate (legs A and C): net heading change over the leg / leg duration. Standard rate = 3 deg/s
#   (AIM 5-3-8). Leg A includes any straight flight after crossing CVA, so it reads below the rate flown in the turn.
STANDARD_RATE = 3.0
STANDARD_LEG_SEC = 60

def leg_stats(df, seg):
    g = df[df["segment"] == seg]
    if g.empty:
        return None
    t = g[TIME_COL].to_numpy()
    dur = t[-1] - t[0]
    turn = float(np.sum(heading_diff(np.diff(g[HEADING_COL].to_numpy()), 0))) # net heading change, + = right
    return {"dur": dur, "turn": turn, "rate": abs(turn) / dur if dur > 0 else np.nan,
            "bank": float(g[ROLL_COL].abs().mean()), "start": t[0], "end": t[-1]}

def write_report(df, filename, da, summary_dir):
    L = [f"{filename}: holding pattern and go-around report (NOT graded; scoring version {VERSION})", ""]
    L.append("HOLDING PATTERN (mission time; paused time excluded)")
    legs = [("5_COC", "Over CVA (cone of confusion)"), ("5_A_Holding", "A  turn to outbound"),
            ("5_B_Holding", "B  outbound leg"), ("5_C_Holding", "C  turn to inbound"), ("5_D_Holding", "D  inbound leg")]
    stats = {seg: leg_stats(df, seg) for seg, _ in legs}
    if all(v is None for v in stats.values()):
        L.append("  No hold flown (the missed approach was not completed to CVA).")
    else:
        L.append(f"  {'Leg':32s}{'Duration':>10s}{'vs 1 min':>10s}{'Heading change':>16s}{'Avg turn rate':>15s}{'vs 3 deg/s':>12s}{'Avg |bank|':>12s}")
        for seg, name in legs:
            v = stats[seg]
            if v is None:
                L.append(f"  {name:32s}{'not flown':>10s}"); continue
            timed = seg in ("5_B_Holding", "5_D_Holding")
            turning = seg in ("5_A_Holding", "5_C_Holding")
            L.append(f"  {name:32s}{v['dur']:9.1f}s"
                     + (f"{v['dur'] - STANDARD_LEG_SEC:+9.1f}s" if timed else f"{'':10s}")
                     + (f"{v['turn']:+15.0f}d" if turning else f"{'':16s}")
                     + (f"{v['rate']:12.2f}d/s" if turning else f"{'':15s}")
                     + (f"{v['rate'] - STANDARD_RATE:+10.2f}d/s" if turning else f"{'':12s}")
                     + f"{v['bank']:11.1f}d")
        flown = [v for v in stats.values() if v is not None]
        L.append(f"  {'Whole hold':32s}{flown[-1]['end'] - flown[0]['start']:9.1f}s")
    L += ["", "  Reference (AIM 5-3-8): inbound leg 1 minute at or below 14,000 ft MSL; outbound timing begins over/abeam",
          "  the fix, whichever occurs later. Turns: 3 deg/s, or 30 deg bank, or 25 deg bank with a flight director,",
          "  whichever requires the least bank. These figures are reported only; leg timing and turn rate are not scored.",
          "  Turn rate here = net heading change / leg duration (d = degrees, + = right turn).", ""]
    L.append("GO-AROUND AT THE DECISION ALTITUDE (900 ft MSL), reported only")
    if pd.isna(da.get("lowest_alt_ft")):
        L.append("  Not available.")
    else:
        L.append(f"  Lowest altitude on the approach: {da['lowest_alt_ft']:.0f} ft MSL"
                 + (" (went below the DA)" if da.get("went_below_DA") else " (went missed above the DA)"))
        def when(s):
            return "n/a" if pd.isna(s) else (f"{s:+.1f} s after first crossing below the DA" if s > 0 else f"{-s:.1f} s before crossing below the DA")
        if not pd.isna(da.get("power_push_alt_ft")):
            L.append(f"  Power push from engine RPM:     {da['power_push_alt_ft']:.0f} ft, {when(da.get('power_push_s_after_DA')) if da.get('went_below_DA') else 'above the DA'}"
                     f"  -> {'LATE' if da.get('late') else 'on time'}")
        if not pd.isna(da.get("lever_push_alt_ft", np.nan)):
            L.append(f"  Power push from throttle lever: {da['lever_push_alt_ft']:.0f} ft, {when(da.get('lever_push_s_after_DA')) if da.get('went_below_DA') else 'above the DA'}"
                     f"  -> {'LATE' if da.get('lever_late') else 'on time'}; lever reached {da.get('lever_max', np.nan):.0%} of full")
        L.append("  Late = power applied at any point after first going below 900 ft (no tolerance). Pushes within ~0.3 s of the")
        L.append("  DA are within the recording resolution. RPM lags the lever by up to ~0.7 s.")
    with open(os.path.join(summary_dir, f"{filename}_report.txt"), "w") as fh:
        fh.write("\n".join(L) + "\n")

# ===================== Data cleaning/processing =====================
def filter_paused(df):
    df = df.copy()
    df = df[df[IS_PAUSED] == 0]
    df = df.reset_index(drop=True)
    return df

def check_data(df, task_type):
    df = df.copy()
    print(f"Read {len(df)} rows...")
    if df.empty:
        print("File is empty."); return None # REMOVED: No row_scores_df to return

    print("Checking required columns...")

    # df = fill_trailing_zeroes(df)

    # Validate if columns exist
    all_cols_ok = True

    if task_type == "missed_approach":
        cols_to_check = MISSED_APPROACH_COLS
    elif task_type == "vor_tracking":
        cols_to_check = VOR_TRACKING_COLS

    for col in cols_to_check:
        if col not in df.columns:
            print(f"  ERROR: Required column '{col}' not found for {task_type} task.")
            all_cols_ok = False

    if not all_cols_ok:
        print("Data checking failed. Exiting.")
        return None

    # # Data trimming (Trim off irrelevant parts of X-Plane that was paused)
    # df = df[df['is_paused'] == 0]

    print("DATA CHECKING SUCCESSFUL.")
    return df

# --- Main Execution Logic ---
def process_flight_data(filename, task_type="missed_approach", data_output_path=None):
    # Processes a single flight data CSV file.

    print(f"\n--- Processing {filename} (Task: {task_type}) ---")

    # ---- Data Cleaning ----
    df = pd.read_csv(filename)
    df = check_data(df, task_type)

    if df is None:
        return 0

    if task_type == "missed_approach":
        df = add_position(df, data_output_path) # Lat/lon for the protected airspace check

    # ---- Detecting segments and scoring them ----
    print("Detecting segments...")
    if task_type == "missed_approach":
        df = detect_missed_approach_segment(df) # Get segments 1-5
        df = detect_cone_of_confusion(df) # Get cone of confusion within segment 5
        df = detect_holding_sections(df) # Get sections A-B within segment 5
        df = end_after_leg_d(df) # Versions 1-2: the flight ends after leg D (no second cone of confusion)
        df = filter_paused(df)
        df = score_missed_approach(df)
    elif task_type == "vor_tracking":
        df = detect_vor_tracking_segment(df)
        df = filter_paused(df)
        df = score_VOR(df)
    else:
        print(f"Unknown task type: {task_type}")
        return None # REMOVED: No row_scores_df to return

    segment_counts = df['segment'].value_counts()
    if not segment_counts.empty:
        print("Segment Detection Counts:\n", segment_counts)
    else:
        print("No segments detected.")

    return df

def analyze_score(df, filename, task_type='missed_approach', summary_dir='.'):
    print(f"--- Aanalyzing scores for {task_type} ---")

    df = df.copy()

    if task_type == "missed_approach":
        df_seg_5 = df[df["segment"].str.contains("5_")]
        df_seg_3 = df[df["segment"].str.startswith("3")] # Segment 3: climb to intercept
        # Create the DataFrame with row indices "time" and "avg_score"
        seg3 = ["3a_Climb_to_Intercept", "3b_Climb_to_Intercept"] if VERSION == 0 else ["3_Climb_to_Intercept"]
        cols = ["1_Final_Approach", "2_Transition_Missed"] + seg3 + ["4_Flying_to_VOR",
                "5_COC", "5_A_Holding", "5_B_Holding", "5_C_Holding", "5_D_Holding", "5_Holding", "OVERALL"]
        result = pd.DataFrame(np.nan, index=["time (seconds)", "avg_score"], columns=cols)

        # Score
        segment_scores = df.groupby("segment")["score"].mean()
        for segment, score in segment_scores.items():
            result.at["avg_score", segment] = score
        result.at["avg_score", "OVERALL"] = df["score"].mean()

        if np.isnan(df_seg_5["score"].mean()): # Segment 5 DNE
            pass
        else:
            result.at["avg_score", "5_Holding"] = df_seg_5["score"].mean()

        if VERSION == 0 or np.isnan(df_seg_3["score"].mean()): # Segment 3 DNE (version 0 reports 3a and 3b)
            pass
        else:
            result.at["avg_score", "3_Climb_to_Intercept"] = df_seg_3["score"].mean() # Row-weighted, same as OVERALL

        # Time
        segment_times = df.groupby("segment")["sys_unix_time"].agg(lambda x: (x.iloc[-1] - x.iloc[0]) / 1000)
        for segment, time in segment_times.items():
            result.at["time (seconds)", segment] = time
        result.at["time (seconds)", "OVERALL"] = (df["sys_unix_time"].iloc[-1] - df["sys_unix_time"].iloc[0]) / 1000

        if np.isnan(df_seg_5["score"].mean()): # Segment 5 DNE
            pass
        else:
            result.at["time (seconds)", "5_Holding"] = (df_seg_5["sys_unix_time"].iloc[-1] - df_seg_5["sys_unix_time"].iloc[0]) / 1000

        if VERSION == 0 or np.isnan(df_seg_3["score"].mean()): # Segment 3 DNE (version 0 reports 3a and 3b)
            pass
        else:
            result.at["time (seconds)", "3_Climb_to_Intercept"] = (df_seg_3["sys_unix_time"].iloc[-1] - df_seg_3["sys_unix_time"].iloc[0]) / 1000

        # If not all segments are available, then automatic fail
        if result.isna().any().any():
            result.at["avg_score", "OVERALL"] = 0

        # Protected airspace (pattern 12, version 2): leaving it at any point in the hold is an automatic fail.
        # avg_score row: 1 = stayed inside, 0 = left it, NaN = not checked (no hold or no position data).
        # time row: seconds spent outside.
        inside, seconds_outside, farthest_outside = check_protected_airspace(df) if VERSION >= 2 else (None, np.nan, np.nan)
        if VERSION >= 2:
            result.at["avg_score", "5_Protected_Airspace"] = np.nan if inside is None else float(inside)
            result.at["time (seconds)", "5_Protected_Airspace"] = seconds_outside
        if inside is False:
            print(f"  Left the protected airspace for {seconds_outside:.1f} s, up to {farthest_outside:.2f} NM outside: automatic fail.")
            result.at["avg_score", "OVERALL"] = 0

    # Getting scores
    elif task_type == "vor_tracking":
        # Create the DataFrame with row indices "time" and "avg_score"
        result = pd.DataFrame(np.nan, index=["time (seconds)", "avg_score"], columns=["VOR_Tracking_OVERALL"])
        result.at["avg_score", "VOR_Tracking_OVERALL"] = df['score'].mean()
        result.at["time (seconds)", "VOR_Tracking_OVERALL"] = (df["sys_unix_time"].iloc[-1] - df["sys_unix_time"].iloc[0]) / 1000

    result.to_csv(os.path.join(summary_dir, f'{filename}_summary.csv'), index=True)
    print(f"Analysis successful. Saved to {os.path.join(summary_dir, f'{filename}_summary.csv')}\n")

    return result

# ===================== Score files and gaze trimming =====================
# From Trimming/package_scoring_versions.py (unchanged logic): the one-row score file per pilot, the combined score
# files, and the raw gaze cut to this version's segments.
SUCCESS = 0.60 # Successful = Overall >= 0.60
STATS = {'AIRSPEED': '_Vind,_kias', 'VSI': '__VVI,__fpm', 'H': 'pilN1,h-def', 'V': 'pilN1,v-def', 'BANK': '_roll,__deg'}

def seg_order():
    s3 = ['3a_Climb_to_Intercept', '3b_Climb_to_Intercept'] if VERSION == 0 else ['3_Climb_to_Intercept']
    return ['1_Final_Approach', '2_Transition_Missed'] + s3 + ['4_Flying_to_VOR', '5_COC', '5_A_Holding',
            '5_B_Holding', '5_C_Holding', '5_D_Holding']

def merged():
    m = {'5_Holding': ['5_COC', '5_A_Holding', '5_B_Holding', '5_C_Holding', '5_D_Holding']}
    if VERSION == 0:
        m['3_Climb_to_Intercept'] = ['3a_Climb_to_Intercept', '3b_Climb_to_Intercept']
    return m

def select(out, name):
    # Rows of a segment, or of a merged segment
    if name == '5_Holding':
        return out['_merged5']
    return out.segment.isin(merged().get(name, [name]))

def mark_merged5(out):
    # Merged 5_Holding = continuous span from the start of segment 5 to the end of leg D
    is5 = out.segment.str.startswith('5_')
    if (out.segment == '5_D_Holding').any():
        is5 &= out.index <= out.index[out.segment == '5_D_Holding'][-1]
    out['_merged5'] = is5
    return out

def score_row(pid, out, summ):
    r = {'PID': pid, 'Task': 'T2'}
    overall = summ.loc['avg_score', 'OVERALL']
    r['Overall_Score'] = round(overall, 3)
    r['Total_Time_Sec'] = round(summ.loc['time (seconds)', 'OVERALL'], 2)
    r['Status'] = 'Successful' if overall >= SUCCESS else 'Unsuccessful'
    r['Task_Complete'] = bool(summ.loc['avg_score', seg_order()].notna().all())
    for seg in seg_order() + list(merged()):
        sel = select(out, seg)
        if seg == '5_COC':
            sel = sel & out['_merged5']
        g = out[sel]
        r[f'{seg}_Score'] = round(g.score.mean(), 4) if len(g) else np.nan
        r[f'{seg}_Time_Sec'] = round((g.sys_unix_time.iloc[-1] - g.sys_unix_time.iloc[0]) / 1000, 2) if len(g) else np.nan
    if VERSION >= 2 and '5_Protected_Airspace' in summ.columns:
        r['Protected_Airspace_Inside'] = summ.loc['avg_score', '5_Protected_Airspace']
        r['Protected_Airspace_Sec_Outside'] = summ.loc['time (seconds)', '5_Protected_Airspace']
    a = out[STATS['AIRSPEED']]
    r.update(MIN_Airspeed=round(a.min(), 2), MAX_Airspeed=round(a.max(), 2), AVG_Airspeed=round(a.mean(), 2),
             Percent_Proper_Airspeed=round(((a >= 80) & (a <= 100)).mean() * 100, 2),
             MIN_VSI=round(out[STATS['VSI']].min(), 2), MAX_VSI=round(out[STATS['VSI']].max(), 2),
             AVG_VSI=round(out[STATS['VSI']].mean(), 2), AVG_ABS_H_Deflection=round(out[STATS['H']].abs().mean(), 4),
             AVG_ABS_V_Deflection=round(out[STATS['V']].abs().mean(), 4),
             AVG_ABS_Bank_Angle=round(out[STATS['BANK']].abs().mean(), 2), MAX_ABS_Bank_Angle=round(out[STATS['BANK']].abs().max(), 2))
    return r

def gaze_intervals(ts, keys):
    # (gp_lo, gp_hi) for each contiguous block of time_sync rows whose recorder row is in this segment
    m = ts.k.isin(keys).values
    out, i = [], 0
    while i < len(m):
        if m[i]:
            j = i
            while j + 1 < len(m) and m[j + 1]:
                j += 1
            out.append((ts.gp_relative_sec.iloc[i], ts.gp_relative_sec.iloc[j]))
            i = j + 1
        else:
            i += 1
    return out

def trim_gaze(pid, out, whole_f, ts_f, gdir):
    # Cut the whole-session gaze (Gazepoint v7.2.0) to this version's segments. The time-sync file gives every
    # recorder row (sys_unix_time) its Gazepoint time (gp_relative_sec = the gaze file's TIME(...) column); a segment's
    # gaze = the gaze rows inside each contiguous block of that segment's recorder rows. Returns rows per segment.
    if not (os.path.exists(whole_f) and os.path.exists(ts_f)):
        print(f"[{pid}] no gaze (whole-session gaze or time-sync file missing)")
        return {}
    if os.path.isdir(gdir):
        shutil.rmtree(gdir)
    os.makedirs(gdir)
    gaze = pd.read_csv(whole_f, low_memory=False)
    tcol = [c for c in gaze.columns if c.startswith('TIME(')][0]
    ts = pd.read_csv(ts_f)
    key = lambda s: np.round(s.astype(float)).astype('int64')
    ts['k'] = key(ts.sys_unix_time)
    unmatched = (~out.sys_unix_time.pipe(key).isin(set(key(ts.sys_unix_time)))).sum()
    if unmatched:
        print(f"[{pid}] WARNING: {unmatched} scored rows not found in the time-sync file")
    shutil.copy(whole_f, f'{gdir}/{pid}_T2_gaze.csv')
    okey = key(out.sys_unix_time)
    segs = [s for s in seg_order() if (out.segment == s).any()]
    groups = segs + [m for m, members in merged().items() if any(s in segs for s in members)]
    counts = {}
    for name in groups:
        sel = select(out, name)
        mask = np.zeros(len(gaze), bool)
        for lo, hi in gaze_intervals(ts, set(okey[sel])):
            mask |= (gaze[tcol] >= lo).values & (gaze[tcol] <= hi).values
        g = gaze[mask].sort_values('CNT')
        if len(g):
            g.to_csv(f'{gdir}/{pid}_T2_{name}_gaze.csv', index=False)
        counts[name] = len(g)
    return counts

# ===================== Main block =====================
PILOTS = [1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24] # P3: Task 1 only (its Task 2 recording is empty, so T2 skips it)
VERSION_NAME = "Raphael's Version (pre-ACS tolerances)"

def main():
    # Defaults: everything is read from this version's folder (the folder this script is in), so the script runs
    # with no arguments after the folder is downloaded. Results go to a separate output folder.
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description="Score the missed approach flights and trim the gaze to this version's segments.")
    parser.add_argument("--data-dir", default=os.path.join(here, "Scoring Inputs", "Raw X-Plane Data"),
                        help="Folder with the recorded P##_T#.csv files (default: Scoring Inputs/Raw X-Plane Data)")
    parser.add_argument("--data-output-dir", default=None,
                        help="Folder with X-Plane Data Output P##_T2.txt files (optional; Raphael's rules do not use it)")
    parser.add_argument("--gaze-dir", default=here,
                        help="Folder holding PXX/PXX_T2_Trimmed_raw_Gazepoint/PXX_T2_gaze.csv, the whole-session gaze (default: this folder)")
    parser.add_argument("--time-sync-dir", default=os.path.join(here, "Scoring Inputs", "Gaze Time Sync"),
                        help="Folder with PXX_T2_time_sync.csv (default: Scoring Inputs/Gaze Time Sync)")
    parser.add_argument("--out-dir", default=os.path.join(here, "Rerun Output"),
                        help="Output folder (default: Rerun Output). The delivered files are never overwritten.")
    parser.add_argument("--pilots", type=int, nargs="+", default=PILOTS)
    parser.add_argument("--task", default="T2", choices=["T1", "T2"])
    args = parser.parse_args()
    print(f"Scoring: {VERSION_NAME}")

    if os.path.abspath(args.out_dir) == here:
        raise SystemExit("--out-dir must not be this version's folder (it would overwrite the delivered files).")
    summary_dir = os.path.join(args.out_dir, 'Summary')
    os.makedirs(summary_dir, exist_ok=True)

    da_rows, score_rows, count_rows = [], [], []
    for p in args.pilots:
        filename = f"P{p}_{args.task}"
        pid = f"P{p}"
        filepath = os.path.join(args.data_dir, f"{filename}.csv")
        if args.data_output_dir:
            data_output_path = os.path.join(args.data_output_dir, f"{filename}.txt")
        else:
            data_output_path = None # Raphael's rules do not use the X-Plane Data Output
        task = 'missed_approach' if args.task == 'T2' else 'vor_tracking'

        if not os.path.exists(filepath):
            print(f"Warning: File {filepath} not found.")
            continue
        print(f"File {filepath} exists. Generating scores...")

        # --- Computing Scores ---
        try:
            pilot_result = process_flight_data(filepath, task_type=task, data_output_path=data_output_path)
        except Exception:
            print(f"ERROR scoring {filename}; skipped:")
            traceback.print_exc()
            continue
        if not isinstance(pilot_result, pd.DataFrame):
            print(f"Skipping {filename}: data check failed.")
            continue

        out_f = os.path.join(args.out_dir, f"{filename}_output.csv")
        pilot_result.to_csv(out_f, index=False)
        print(f"Scores saved to {out_f}\n")

        analyze_score(pilot_result, filename, task, summary_dir=summary_dir)

        if task == 'missed_approach':
            da = detect_go_around_power(pilot_result)
            pd.DataFrame([{"pilot": filename, **da}]).to_csv(os.path.join(summary_dir, f"{filename}_decision_altitude.csv"), index=False)
            da_rows.append({"pilot": filename, **da})
            write_report(pilot_result, filename, da, summary_dir)

            # --- Score file and gaze trimmed to this version's segments ---
            out = mark_merged5(pd.read_csv(out_f, low_memory=False))
            summ = pd.read_csv(os.path.join(summary_dir, f"{filename}_summary.csv"), index_col=0)
            pdir = os.path.join(args.out_dir, pid)
            os.makedirs(pdir, exist_ok=True)
            score_rows.append(score_row(pid, out, summ))
            pd.DataFrame([score_rows[-1]]).to_csv(os.path.join(pdir, f"{pid}_T2_score.csv"), index=False)
            counts = trim_gaze(pid, out,
                               os.path.join(args.gaze_dir, pid, f"{pid}_T2_Trimmed_raw_Gazepoint", f"{pid}_T2_gaze.csv"),
                               os.path.join(args.time_sync_dir, f"{pid}_T2_time_sync.csv"),
                               os.path.join(pdir, f"{pid}_T2_Trimmed_raw_Gazepoint"))
            count_rows += [{'PID': pid, 'segment': s, 'gaze_rows': n} for s, n in counts.items()]
            if counts:
                print(f"[{pid}] gaze trimmed to {len(counts)} segment files")

    if da_rows:
        pd.DataFrame(da_rows).to_csv(os.path.join(summary_dir, "decision_altitude_all.csv"), index=False)
    if score_rows:
        comb = pd.DataFrame(score_rows)
        comb.to_csv(os.path.join(args.out_dir, 'combined_T2scores_with_p17.csv'), index=False)
        comb[comb.PID != 'P17'].to_csv(os.path.join(args.out_dir, 'combined_T2scores.csv'), index=False)
        pd.DataFrame(count_rows).to_csv(os.path.join(args.out_dir, 'gaze_row_counts.csv'), index=False)
    print("--- Script Finished ---")


if __name__ == "__main__":
    main()
