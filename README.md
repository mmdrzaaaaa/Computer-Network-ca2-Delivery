# CA2 verification and Windows setup

The project uses **OMNeT++ 6.4.0** and **INET 4.7.0**. The group parameter files are included, as are the scalar, vector, and short event-log results. You can read the PDF immediately and regenerate the analysis without installing a simulator.

## Regenerate tables and figures on Windows

1. Extract the CA2 archive so `report.pdf` and the `ca2` folder sit side by side. In File Explorer, open `ca2`, click the address bar, type `powershell`, and press Enter.
2. Run `py -3 --version`. If Windows cannot find Python, install Python 3.12 x64 from [python.org](https://www.python.org/downloads/windows/) and reopen PowerShell.
3. Run the commands below. The first creates an isolated Python environment in the project. The second installs NumPy, pandas, SciPy, and Matplotlib. Each analysis then reads its phase's bundled `results` and writes its plots into that phase's `figures`.

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe phase1\analyze_phase1.py
   .\.venv\Scripts\python.exe phase2\analyze_phase2.py
   .\.venv\Scripts\python.exe phase3\analyze_phase3.py
   ```

   The notebooks are optional. To use them, install `jupyterlab` in that environment and launch `.\.venv\Scripts\python.exe -m jupyterlab` from `ca2`.

## Install the simulator and import CA2 on Windows

1. Download the Windows x86-64 asset, **`omnetpp-6.4.0-windows-x86_64.7z`**, on the [official 6.4.0 release page](https://github.com/omnetpp/omnetpp/releases/tag/omnetpp-6.4.0). Extract it with Windows' built-in archive extractor if it supports 7z, or [7-Zip](https://www.7-zip.org/). Use a short ASCII path such as `C:\omnetpp-6.4.0`.
2. Double-click `mingwenv.cmd` inside that directory. In its Bash terminal, run these commands one at a time. Wait for the build to finish. The distribution supplies its own toolchain.

   ```bash
   ./configure
   make -j4
   omnetpp
   ```

3. Pick a workspace with a short ASCII path, for example `C:\omnet-workspace`. Choose **Install INET Framework** on first launch, or go to **Help → Install Simulation Models**. Select **INET 4.7.0**. If the wizard does not offer that version, download [the INET 4.7.0 release](https://github.com/inet-framework/inet/releases/tag/v4.7.0), extract it, and import its `inet` project from the IDE.
4. Put the extracted CA2 project at a short path such as `C:\cn-ca2\ca2`. In the IDE, use **File → Import → General → Existing Projects into Workspace**, select that `ca2` folder, and click **Finish**. Project Explorer should show both `inet` and `ca2`. For each project, right-click it and set **Build Configurations → Set Active → release**. Use **Project → Build All**. Phase 2 needs the resulting CA2 DLL.
5. For a quick GUI check, open `ca2/phase1/omnetpp.ini`, choose **Run As → OMNeT++ Simulation**, then select `Timing`. Start the run. When the simulator reaches its time limit, select **Simulate → Conclude Simulation** or close the window so it writes the scalars. Use a separate extracted copy if you want the original archived results at hand.
6. To rerun through Bash, open `mingwenv.cmd`, source INET's `setenv`, and run the supplied script from `ca2`. Replace the example directory below with the actual path to the installed INET project. Bash sees `C:\` as `/c/`.

   ```bash
   source /c/omnet-workspace/inet/setenv
   cd /c/cn-ca2/ca2
   bash run_all_sims.sh --smoke
   bash run_all_sims.sh --jobs 4
   ```

   `--smoke` runs seed 0 for each configuration and both HiddenTrace thresholds. The runner passes `--repeat=5` to the three supplied Phase 2 configs. The full run stores separate outputs in `ca2/runs/<timestamp>/phase{1,2,3}`. Use `--config NAME` to run selected configurations and `--output NEW_DIRECTORY` to specify a fresh output directory. If the script cannot find the CA2 DLL, set `CA2_LIB` to its exact path or build the project in release mode. The included `InetWindowsFix.cc` is part of the instructor template.

## Reproduce the GUI evidence

- **Timing and HiddenTrace.** In Project Explorer, expand `ca2/phase1/results` and open `Timing-#0.elog`, `HiddenTrace-rtsThreshold=3000B-#0.elog`, or `HiddenTrace-rtsThreshold=100B-#0.elog`. In the Sequence Chart use **Preset Configuration → Network Node** and **Timeline Mode → Linear**. `Ctrl+Shift+G` opens **Go to Simulation Time**. Use the zoom controls to frame the exchange and keep the file tab and time scale visible. Timing's second DATA starts at **499.067 µs**. The unprotected arrivals overlap at **169.334–286.334 µs**. In the protected trace, the CTS reaches the other station at **151.667 µs** and its NAV is set through **355.667 µs**.
- **Sweep.** Open `ca2/phase1/Sweep.anf`, go to **Charts**, and open **Sweep throughput and 95% confidence intervals**. It reads all 50 Sweep scalar files, converts counts to goodput, and groups by `n`. If the IDE Python runtime lacks packages, install the requirements into the Python environment used by the OMNeT++ shell, then relaunch the IDE from that shell. The chart requires NumPy, pandas, SciPy, and Matplotlib.
- **Phase 2 queue.** Right-click `ca2/phase2/omnetpp.ini` and choose **Run As → OMNeT++ Simulation**. Pick `DownlinkAirtime`, run briefly, then pause. In the Qtenv object tree expand `ap → wlan[0] → mac → dcf → channelAccess` and open `pendingQueue` in the graphical inspector. Capture the classifier, scheduler, and six per-station queues. Double-click an on-air DATA message or inspect the packet in an event to see the 864-byte MPDU. Use `Win+Shift+S` to capture the simulator window or required region.
- **Phase 3 noise.** Start `Survey` in Qtenv, open the object tree and select `radioMedium → backgroundNoise`. The `power` parameter is `-110 dBm`. The meter radios expose the `-85 dBm` sensitivity under each `receiver`.

The PDF and bundled figures use the supplied full experiment. To plot a fresh full experiment separately, change the example path below to your run's directory and use the corresponding phase number. The five-run confidence intervals require the full study.

```powershell
.\.venv\Scripts\python.exe phase1\analyze_phase1.py --results-dir runs\my-full-run\phase1 --output-dir runs\my-full-run\phase1\figures
```
