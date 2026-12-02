

# ALEN-Workbench.ps1 v4 - fixed left nav bar, center content area, right detail
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

function Get-Json([string]$url, [int]$timeout = 6) {
  try {
    $h = @{ "X-Agent-Key" = (Get-Content "$env:APPDATA\app\agent-key.txt" -Raw -ErrorAction SilentlyContinue).Trim() }
    return Invoke-RestMethod -Uri $url -Headers $h -TimeoutSec $timeout
  } catch { return $null }
}
function Mk-Btn([string]$t, [int]$x, [int]$y, [int]$w, [int]$h) {
  $b = New-Object System.Windows.Forms.Button
  $b.Text = $t; $b.Left=$x; $b.Top=$y; $b.Width=$w; $b.Height=$h
  $b.FlatStyle = "Flat"; $b.BackColor = [System.Drawing.Color]::FromArgb(30,30,46)
  $b.ForeColor = [System.Drawing.Color]::FromArgb(216,216,232)
  $b.TextAlign = [System.Drawing.ContentAlignment]::MiddleLeft
  return $b
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "ALEN 工作台"
$form.Size = New-Object System.Drawing.Size(1380, 880)
$form.StartPosition = "CenterScreen"
$form.BackColor = [System.Drawing.Color]::FromArgb(18,18,28)
$form.ForeColor = [System.Drawing.Color]::FromArgb(216,216,232)

# header
$hdr = New-Object System.Windows.Forms.Panel
$hdr.Dock="Top"; $hdr.Height=46
$hdr.BackColor=[System.Drawing.Color]::FromArgb(20,20,32)
$form.Controls.Add($hdr)
$lbl=New-Object System.Windows.Forms.Label
$lbl.Text="ALEN 工作台"; $lbl.Left=14; $lbl.Top=12; $lbl.Width=180
$lbl.Font=New-Object System.Drawing.Font("Segoe UI",13,[System.Drawing.FontStyle]::Bold)
$lbl.ForeColor=[System.Drawing.Color]::White
$hdr.Controls.Add($lbl)
$st=New-Object System.Windows.Forms.Label
$st.Text="连接中…"; $st.Left=200; $st.Top=14; $st.Width=300
$hdr.Controls.Add($st)
$bRefresh=Mk-Btn "刷新" 1090 8 70 30; $hdr.Controls.Add($bRefresh)
$bQuota=Mk-Btn "额度" 1170 8 70 30; $hdr.Controls.Add($bQuota)
$bToggleL=Mk-Btn "侧栏" 1250 8 70 30; $hdr.Controls.Add($bToggleL)

# split: fixed nav (left) | rest
$split=New-Object System.Windows.Forms.SplitContainer
$split.Dock="Fill"; $split.Orientation="Vertical"; $split.SplitterDistance=230
$form.Controls.Add($split)

# ===== LEFT: fixed task nav bar =====
$nav=$split.Panel1
$nav.BackColor=[System.Drawing.Color]::FromArgb(16,16,26)

# brand row
$brand=New-Object System.Windows.Forms.Label
$brand.Text="AIR - Sora"; $brand.Left=14; $brand.Top=14; $brand.Width=200
$brand.Font=New-Object System.Drawing.Font("Segoe UI",12,[System.Drawing.FontStyle]::Bold)
$brand.ForeColor=[System.Drawing.Color]::FromArgb(255,120,150)
$nav.Controls.Add($brand)

# new task button
$bNew=Mk-Btn "+ 新建任务" 12 48 206 32; $nav.Controls.Add($bNew)

# fixed nav items (like screenshot: 额度总览 / 协作台 / 全员会 / 自动化 ...)
$navItems=@(
  @("quota","额度总览"),
  @("team","协作台"),
  @("all","全员会"),
  @("auto","自动化"),
  @("board","任务看板"),
  @("tools","工具台")
)
$navBtns=@{}
$y=92
foreach($it in $navItems){
  $key=$it[0]; $txt=$it[1]
  $b=Mk-Btn $txt 12 $y 206 34
  $nav.Controls.Add($b)
  $navBtns[$key]=$b
  $y+=42
}
# active highlight helper
$script:ActiveNav="quota"
function Set-ActiveNav([string]$key){
  $script:ActiveNav=$key
  foreach($k in $navBtns.Keys){
    $b=$navBtns[$k]
    if($k -eq $key){
      $b.BackColor=[System.Drawing.Color]::FromArgb(255,235,242)
      $b.ForeColor=[System.Drawing.Color]::FromArgb(180,30,70)
    } else {
      $b.BackColor=[System.Drawing.Color]::FromArgb(30,30,46)
      $b.ForeColor=[System.Drawing.Color]::FromArgb(216,216,232)
    }
  }
}
Set-ActiveNav "quota"

# ===== REST: center content + right detail =====
$ra=$split.Panel2
$ra.BackColor=[System.Drawing.Color]::FromArgb(18,18,28)

# right detail panel (dock right)
$dp=New-Object System.Windows.Forms.Panel
$dp.Dock="Right"; $dp.Width=300
$dp.BackColor=[System.Drawing.Color]::FromArgb(14,14,22)
$ra.Controls.Add($dp)
$ld=New-Object System.Windows.Forms.Label
$ld.Text="任务详情"; $ld.Left=10; $ld.Top=8; $ld.Width=270
$ld.Font=New-Object System.Drawing.Font("Segoe UI",11,[System.Drawing.FontStyle]::Bold)
$ld.ForeColor=[System.Drawing.Color]::White
$dp.Controls.Add($ld)
$detail=New-Object System.Windows.Forms.TextBox
$detail.Multiline=$true; $detail.ReadOnly=$true; $detail.ScrollBars="Both"
$detail.Dock="Fill"
$detail.BackColor=[System.Drawing.Color]::FromArgb(10,10,18)
$detail.ForeColor=[System.Drawing.Color]::FromArgb(200,200,215)
$detail.Font=New-Object System.Drawing.Font("Consolas",10)
$dp.Controls.Add($detail)

# center content title
$lc=New-Object System.Windows.Forms.Label
$lc.Text="额度总览"; $lc.Dock="Top"; $lc.Height=34
$lc.Font=New-Object System.Drawing.Font("Segoe UI",12,[System.Drawing.FontStyle]::Bold)
$lc.ForeColor=[System.Drawing.Color]::White
$ra.Controls.Add($lc)

# center content list (switch by nav)
$content=New-Object System.Windows.Forms.ListBox
$content.Dock="Fill"
$content.BackColor=[System.Drawing.Color]::FromArgb(10,10,18)
$content.ForeColor=[System.Drawing.Color]::FromArgb(216,216,232)
$content.Font=New-Object System.Drawing.Font("Consolas",10)
$ra.Controls.Add($content)

# data
$script:T=@()
function Load-QuotaContent {
  $d=Get-Json "http://127.0.0.1:8790/quota" 5
  $content.Items.Clear()
  $lc.Text="额度总览 · 线路状态"
  if($null -eq $d -or $null -eq $d.lines){[void]$content.Items.Add("额度桥离线(8790)");return}
  foreach($l in $d.lines){
    $mark=if($l.auth -eq "ok" -or $l.usable -gt 0){"OK"}elseif([string]$l.status -match "blocked"){"DOWN"}else{"WARN"}
    $days=if($null -ne $l.days){"剩$($l.days)天"}else{""}
    [void]$content.Items.Add("[$mark] $($l.id)  $days  可用$($l.usable)/$($l.models)")
  }
}
function Load-TaskContent {
  $d=Get-Json "http://127.0.0.1:8770/tasks"
  if($null -eq $d){$st.Text="任务池离线(8770)";$st.ForeColor=[System.Drawing.Color]::FromArgb(255,68,102);return}
  $script:T=@($d.tasks)
  $st.Text="已连接 · $($script:T.Count) 任务"; $st.ForeColor=[System.Drawing.Color]::FromArgb(68,255,136)
  $content.Items.Clear(); $lc.Text="任务看板 · 全部 $($script:T.Count) 条"
  $pref=@{pending="待";claimed="做";done="完";failed="败";deleted="档"}
  foreach($t in $script:T){
    $s=[string]$t.status; $p=if($pref.ContainsKey($s)){$pref[$s]}else{"?"}
    [void]$content.Items.Add("[$p] $($t.id) | $($t.agent) | $($t.title)")
  }
}
function Load-TextContent([string]$title,[string]$text){
  $lc.Text=$title; $content.Items.Clear()
  $content.Items.AddRange(($text -split "`n"))
}

# nav click handlers
$navBtns["quota"].Add_Click({ Set-ActiveNav "quota"; Load-QuotaContent })
$navBtns["team"].Add_Click({ Set-ActiveNav "team"; Load-TextContent "协作台 · Agent 状态" "大肥鱼(微信入口): 在线`nopencode(编码线): 在线`nzcode(桌面): 在线`dhermes: 待命`n微信Agent: 在线`n`n任务派发走 outbox 8770`n多 Agent 轮转调度器每 3 分钟一轮" })
$navBtns["all"].Add_Click({ Set-ActiveNav "all"; Load-TextContent "全员会 · 会议纪要" "会议 · DS 插件哲学落地`n- zcode: 授权层 off/observe/auto`n- hermes: 共享记忆层 memories`n- 微信Agent: 统一 hub.env + CLI 包装`n`n全部已落地到 agent-hub (8790)" })
$navBtns["auto"].Add_Click({ Set-ActiveNav "auto"; Load-TextContent "自动化 · 定时任务" "TokenMeter 每日积分领取`n任务池轮转 3 分钟/轮`nagent-hub 自主巡检 30 分钟`nGS3 下载监控`n`n详见 knowledge/ 与 DOWNLOADS.md" })
$navBtns["board"].Add_Click({ Set-ActiveNav "board"; Load-TaskContent })
$navBtns["tools"].Add_Click({ Set-ActiveNav "tools"; Load-TextContent "工具台 · alen-tools" "hub.py: list / search / fetch / agents / meeting / xianyu`nlocal_agents: 13 项已登记`n`n点顶部『额度』刷新线路；双击列表项看详情" })

$bNew.Add_Click({ try { Start-Process "python" -ArgumentList "D:\Backup\Documents\deepseek-harness\alen-tools\hub.py","list" } catch {} })
$bRefresh.Add_Click({ if($script:ActiveNav -eq "board"){Load-TaskContent}else{Load-QuotaContent} })
$bQuota.Add_Click({ Set-ActiveNav "quota"; Load-QuotaContent })
$bToggleL.Add_Click({ $split.Panel1Collapsed = -not $split.Panel1Collapsed })

$content.Add_SelectedIndexChanged({
  if($null -eq $content.SelectedItem){return}
  $sel=[string]$content.SelectedItem
  if($sel -match '^\[.\]\s*(out-[^\s|]+)'){
    $id=$Matches[1]
    $t=$script:T | Where-Object{$_.id -eq $id} | Select-Object -First 1
    if($null -ne $t){
      $dt=[DateTimeOffset]::FromUnixTimeMilliseconds([long]$t.createdAt).LocalDateTime
      $detail.Text="ID: $($t.id)`n代理: $($t.agent)`n状态: $($t.status)`n时间: $dt`n`n$($t.text)"
    }
  } else { $detail.Text=$sel }
})

# initial
Load-TaskContent
Set-ActiveNav "quota"
Load-QuotaContent
$timer=New-Object System.Windows.Forms.Timer
$timer.Interval=30000
$timer.Add_Tick({ if($script:ActiveNav -eq "board"){Load-TaskContent}elseif($script:ActiveNav -eq "quota"){Load-QuotaContent} })
$timer.Start()
$form.ShowDialog() | Out-Null
