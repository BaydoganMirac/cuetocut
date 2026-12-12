$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Text.Encoding]::UTF8
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$data = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voices = $speech.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en' }
    if ($data.voice) {
        $voices = $voices | Where-Object { $_.VoiceInfo.Name -ceq $data.voice }
    }
    $voice = $voices | Sort-Object @{Expression={ $_.VoiceInfo.Culture.Name -ne 'en-US' }},
        @{Expression={ $_.VoiceInfo.Gender -ne 'Female' }}, @{Expression={ $_.VoiceInfo.Name }} | Select-Object -First 1
    if (-not $voice) { throw 'No enabled English speech synthesis voice.' }
    $speech.SelectVoice($voice.VoiceInfo.Name)
    if ($speech.Voice.Name -cne $voice.VoiceInfo.Name -or $speech.Voice.Culture.TwoLetterISOLanguageName -ne 'en') {
        throw 'The English voice could not be selected.'
    }
    if ($data.probe) {
        [Console]::WriteLine($speech.Voice.Name)
        return
    }
    $speech.SetOutputToWaveFile([string]$data.path)
    $speech.Speak([string]$data.text)
} finally {
    $speech.Dispose()
}
