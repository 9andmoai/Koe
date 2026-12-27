Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime] | Out-Null
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$rows = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'voice.json'), [Text.Encoding]::UTF8) | ConvertFrom-Json
foreach ($name in @('Ichiro')) {
  $out = Join-Path $PSScriptRoot 'voice'; New-Item -ItemType Directory -Force $out | Out-Null
  $s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
  $s.Voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -eq "Microsoft $name" }
  foreach ($r in $rows) {
    $task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($s.SynthesizeTextToStreamAsync($r.text)))
    $task.Wait(); $st = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.Result)
    $f = [IO.File]::Create((Join-Path $out ('{0:00}.wav' -f $r.id))); $st.CopyTo($f); $f.Close()
  }
}
