param([string]$OutDir = "V:\PICO\assets-src\voice")
Add-Type -AssemblyName System.Speech
$lines = [ordered]@{
  "line1" = "Oh, there you are! Come, sit with me for a minute.";
  "line2" = "I was just thinking about that trip to the beach. You refused to come out of the sea, remember?";
  "line3" = "You still hum that song when you cook, don't you? I can tell."
}
$all = @{}
foreach ($k in $lines.Keys) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice("Microsoft Zira Desktop")
  $s.Rate = -1
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
  $wav = Join-Path $OutDir ($k + ".wav")
  $s.SetOutputToWaveFile($wav, $fmt)
  $vis = New-Object System.Collections.ArrayList
  Register-ObjectEvent -InputObject $s -EventName VisemeReached -SourceIdentifier "vis_$k" -Action {
    [void]$Event.MessageData.Add(@{ t = [int]$EventArgs.AudioPosition.TotalMilliseconds; d = [int]$EventArgs.Duration.TotalMilliseconds; v = $EventArgs.Viseme })
  } -MessageData $vis | Out-Null
  $s.Speak($lines[$k])
  Start-Sleep -Milliseconds 300
  Unregister-Event -SourceIdentifier "vis_$k"
  $s.SetOutputToNull(); $s.Dispose()
  $all[$k] = @{ text = $lines[$k]; visemes = @($vis | Sort-Object { $_.t }) }
  Write-Output ("{0}: {1} visemes, {2} bytes" -f $k, $vis.Count, (Get-Item $wav).Length)
}
$all | ConvertTo-Json -Depth 5 -Compress | Out-File -Encoding utf8 (Join-Path $OutDir "visemes_raw.json")
