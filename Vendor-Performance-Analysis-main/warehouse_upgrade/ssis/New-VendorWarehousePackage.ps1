# Windows PowerShell 5.1 with SQL Server Integration Services runtime installed.
# Generates a genuine .dtsx using the official ManagedDTS runtime.
# ETL transformations are in Python/SQLite; SSIS orchestrates the process and validation.
param(
  [Parameter(Mandatory=$true)][string]$ManagedDtsDll,
  [Parameter(Mandatory=$true)][string]$PythonExe,
  [Parameter(Mandatory=$true)][string]$DataDirectory,
  [string]$OutputDirectory,
  [string]$PackagePath
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root "output" }
if (-not $PackagePath) { $PackagePath = Join-Path $PSScriptRoot "VendorWarehouse.dtsx" }
$OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)
$DataDirectory = (Resolve-Path $DataDirectory).Path
$PythonExe = (Resolve-Path $PythonExe).Path
$warehouse = Join-Path $OutputDirectory "warehouse.db"
Add-Type -Path (Resolve-Path $ManagedDtsDll).Path
$package = New-Object Microsoft.SqlServer.Dts.Runtime.Package
$package.Name = "VendorWarehouse"
$package.Description = "Build dimensional SQLite warehouse and independently verify reconciliation."
$package.ProtectionLevel = [Microsoft.SqlServer.Dts.Runtime.DTSProtectionLevel]::DontSaveSensitive
function Add-ProcessTask([string]$name,[string]$arguments) {
    $task = $package.Executables.Add("STOCK:ExecuteProcessTask")
    $task.Name = $name
    $task.FailPackageOnFailure = $true
    $task.InnerObject.Executable = $PythonExe
    $task.InnerObject.Arguments = $arguments
    $task.InnerObject.WorkingDirectory = $root
    $task.InnerObject.RequireFullFileName = $true
    $task.InnerObject.FailTaskIfReturnCodeIsNotSuccessValue = $true
    $task.InnerObject.SuccessValue = 0
    return $task
}
$etlArgs = '"{0}" --data "{1}" --db "{2}" --out "{3}"' -f (Join-Path $root "etl.py"),$DataDirectory,$warehouse,$OutputDirectory
$checkArgs = '"{0}" --db "{1}"' -f (Join-Path $root "verify_output.py"),$warehouse
$etl = Add-ProcessTask "Build dimensional warehouse" $etlArgs
$check = Add-ProcessTask "Reconcile warehouse totals" $checkArgs
$constraint = $package.PrecedenceConstraints.Add($etl,$check)
$constraint.Value = [Microsoft.SqlServer.Dts.Runtime.DTSExecResult]::Success
$app = New-Object Microsoft.SqlServer.Dts.Runtime.Application
$app.SaveToXml([IO.Path]::GetFullPath($PackagePath),$package,$null)
Write-Host "Generated $PackagePath"
Write-Host "Run with the installed SSIS dtexec executable: dtexec /F `"$PackagePath`""
