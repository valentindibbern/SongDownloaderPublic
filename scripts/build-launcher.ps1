param([Parameter(Mandatory=$true)][string]$Source, [Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition (Get-Content -LiteralPath $Source -Raw) -Language CSharp -OutputAssembly $Destination -OutputType ConsoleApplication
