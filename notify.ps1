param(
    [Parameter(Mandatory = $true)][string]$Title,
    [Parameter(Mandatory = $false)][string]$Message = "",
    [ValidateSet("short", "long")][string]$Duration = "long",
    [string]$AppId = "Bedtime Guardian",
    [switch]$Silent
)

$ErrorActionPreference = "Stop"

[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null

$audio = if ($Silent) {
    '<audio silent="true" />'
} else {
    '<audio src="ms-winsoundevent:Notification.Reminder" loop="false" />'
}

$xml = @"
<toast duration="$Duration">
    <visual>
        <binding template="ToastGeneric">
            <text id="1"></text>
            <text id="2"></text>
        </binding>
    </visual>
    $audio
</toast>
"@

$document = New-Object Windows.Data.Xml.Dom.XmlDocument
$document.LoadXml($xml)
$textNodes = $document.GetElementsByTagName("text")
$textNodes.Item(0).InnerText = $Title
$textNodes.Item(1).InnerText = $Message

$toast = [Windows.UI.Notifications.ToastNotification]::new($document)
$toast.Group = "BedtimeGuardian"
$toast.Tag = "BedtimeGuardian"
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($AppId)
$notifier.Show($toast)
