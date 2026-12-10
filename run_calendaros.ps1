
param(
    [switch]$Publish
)

# CalendarOS v1.0
# Automated extraction, generation, validation and publishing

$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$python = "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe"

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

Start-Transcript -Path $logFile

try {
    Write-Host "CalendarOS v1.0 starting"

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
