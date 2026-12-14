param([Parameter(Mandatory)][string]$LocalRoot)
$ErrorActionPreference='Stop'
$source=(Get-Item $PSScriptRoot).Parent.Parent.FullName
foreach($name in 'nvim','nvim-lite'){
 $folder=if($name -eq 'nvim'){'nvim-full'}else{'nvim-lite'}
 $target=Join-Path $source $folder
 $path=Join-Path $LocalRoot $name
 if(!(Test-Path "$target/init.lua")){throw "Missing $folder/init.lua"}
 $item=Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
 if(!$item){$item=New-Item -ItemType Junction -Path $path -Target $target}
 if($item.LinkType -notin 'Junction','SymbolicLink' -or $item.Target -ne $target){throw "Review existing path: $path"}
}
