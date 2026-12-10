
param(
    [switch]$Publish
)

# CalendarOS v1.0
# Automated extraction, generation, validation and publishing

$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$python = "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe"
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$emulator = "$env:LOCALAPPDATA\Android\Sdk\emulator\emulator.exe"
$avdName = "Pixel_8"
$bootTimeout = 300

# Create a directory for execution logs
$logDirectory = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

$timestamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$logFile = Join-Path $logDirectory "calendaros_$timestamp.log"

# Execute a command and stop if it fails
function Invoke-Step {
    param(
        [string]$Name,
        [scriptblock]$Command
    )

    Write-Host "`n========================================"
    Write-Host $Name
    Write-Host (Get-Date)
    Write-Host "========================================"

    & $Command

    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}
function Initialize-Emulator {

    Write-Host "Checking Android emulator..."

    # Check whether our target emulator is running
    $devices = & $adb devices

    $device = $null

    foreach ($line in $devices) {

        if ($line -match '^(emulator-\d+)\s+device$') {

            $serial = $Matches[1]
            $name = & $adb -s $serial emu avd name

            if ($name -contains $avdName) {
                $device = $serial
                break
            }
        }
    }

    # Start emulator if necessary
    if ($null -eq $device) {

        Write-Host "Starting $avdName emulator..."

        Start-Process -FilePath $emulator `
            -ArgumentList "-avd $avdName"

    } else {
        Write-Host "$avdName is already running."
    }

    # Wait for Android to become operational
    $timer = [System.Diagnostics.Stopwatch]::StartNew()

    while ($timer.Elapsed.TotalSeconds -lt $bootTimeout) {

        $devices = & $adb devices

        foreach ($line in $devices) {

            if ($line -match '^(emulator-\d+)\s+device$') {

                $serial = $Matches[1]
                $name = & $adb -s $serial emu avd name

                if ($name -contains $avdName) {

                    $bootStatus = & $adb -s $serial shell getprop sys.boot_completed

                    if ($bootStatus -eq "1") {

                        $env:ANDROID_SERIAL = $serial

                        Write-Host "Android boot confirmed."
                        Write-Host "Startup time: $([math]::Round($timer.Elapsed.TotalSeconds, 1)) seconds"

                        return
                    }
                }
            }
        }

        Write-Host "Waiting for Android..."
        Start-Sleep -Seconds 5
    }

    throw "Android emulator failed to become ready within $bootTimeout seconds."
}

function Initialize-LifeTime {

    Write-Host "Launching Life Time..."

    & $adb shell monkey `
        -p com.lifetimefitness.interests.fitness `
        -c android.intent.category.LAUNCHER 1

    if ($LASTEXITCODE -ne 0) {
        throw "Life Time launch failed."
    }

    Start-Sleep -Seconds 15
}
Start-Transcript -Path $logFile

try {
    Write-Host "CalendarOS v1.0 starting"
    Initialize-Emulator
    Initialize-LifeTime
    # Step 1: Extract class schedules
    Invoke-Step "Schedule extraction" {
        & $python main.py
    }

    # Step 2: Generate calendar files
    Invoke-Step "Calendar generation" {
        & $python calendar_generator.py
    }

    # Step 3: Validate calendar files
    Invoke-Step "Calendar validation" {
        & $python validate_calendar.py
    }

    # Step 4: Publish validated calendars
    if ($Publish) {
        Invoke-Step "Stage calendar files" {
            git add -- docs/edina.ics docs/slp.ics
        }

        git diff --cached --quiet -- docs/edina.ics docs/slp.ics
        $diffResult = $LASTEXITCODE

        if ($diffResult -eq 1) {
            Invoke-Step "Commit calendars" {
                git commit -m "CalendarOS automated refresh $timestamp" -- docs/edina.ics docs/slp.ics
            }
        }
        elseif ($diffResult -eq 0) {
            Write-Host "No calendar changes to commit."
        }
        else {
            throw "Unable to check calendar changes."
        }

        Invoke-Step "Push calendars to GitHub" {
            git push
        }
    }
    else {
        Write-Host "Local test mode: publishing skipped."
    }

    Write-Host "`nCalendarOS completed successfully."
}
catch {
    Write-Host "`nCalendarOS FAILED: $_" -ForegroundColor Red
    exit 1
}
finally {
    Stop-Transcript
}

exit 0
