package com.anirban.autovideoeditor

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// Samsung One UI Inspired Palette (Android 16)
private val OneUiBlue = Color(0xFF0381FE)
private val OneUiDarkBg = Color(0xFF000000)
private val OneUiDarkCard = Color(0xFF17171A)
private val OneUiLightBg = Color(0xFFF6F6F8)
private val OneUiLightCard = Color(0xFFFFFFFF)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val dark = isSystemInDarkTheme()
            val scheme = if (dark) {
                darkColorScheme(
                    primary = OneUiBlue,
                    background = OneUiDarkBg,
                    surface = OneUiDarkCard,
                    surfaceVariant = Color(0xFF232328),
                )
            } else {
                lightColorScheme(
                    primary = OneUiBlue,
                    background = OneUiLightBg,
                    surface = OneUiLightCard,
                    surfaceVariant = Color(0xFFEAECEF),
                )
            }
            MaterialTheme(colorScheme = scheme) {
                OneUiStudioApp()
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OneUiStudioApp() {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("studio_prefs", Context.MODE_PRIVATE) }
    var serverUrl by remember { mutableStateOf(prefs.getString("server_url", "http://192.168.1.100:8000") ?: "http://192.168.1.100:8000") }
    var selectedTab by remember { mutableIntStateOf(0) }
    var connectedCount by remember { mutableStateOf<Int?>(null) }
    var statusMsg by remember { mutableStateOf("Enter your PC Wi-Fi IP to connect") }
    var grids by remember { mutableStateOf<List<GridItem>>(emptyList()) }
    var activeGate by remember { mutableStateOf<GatePrompt?>(null) }
    var ytPack by remember { mutableStateOf(YoutubePack()) }
    var uploading by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    val mediaPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
        if (uris.isNotEmpty()) {
            uploading = true
            scope.launch {
                var okCount = 0
                uris.forEachIndexed { idx, uri ->
                    statusMsg = "Uploading ${idx + 1}/${uris.size}..."
                    val r = StudioApi.uploadUri(serverUrl, context.contentResolver, uri)
                    if (r.isSuccess) okCount++
                }
                uploading = false
                statusMsg = "Uploaded $okCount/${uris.size} clips to raw_input/"
                StudioApi.pingAndRawCount(serverUrl).onSuccess { connectedCount = it }
            }
        }
    }

    // Live polling every 2.5s when on Pipeline tab
    LaunchedEffect(selectedTab, serverUrl) {
        while (selectedTab == 1) {
            StudioApi.fetchGrids(serverUrl).onSuccess { grids = it }
            activeGate = StudioApi.fetchActiveGate(serverUrl)
            delay(2500)
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                NavigationBarItem(
                    selected = selectedTab == 0,
                    onClick = { selectedTab = 0 },
                    icon = { Icon(Icons.Rounded.Home, contentDescription = "Studio") },
                    label = { Text("Studio") }
                )
                NavigationBarItem(
                    selected = selectedTab == 1,
                    onClick = { selectedTab = 1 },
                    icon = { Icon(Icons.Rounded.Tune, contentDescription = "Pipeline") },
                    label = { Text("12 Stages") }
                )
                NavigationBarItem(
                    selected = selectedTab == 2,
                    onClick = {
                        selectedTab = 2
                        scope.launch { StudioApi.fetchYoutubePack(serverUrl).onSuccess { ytPack = it } }
                    },
                    icon = { Icon(Icons.Rounded.VideoLibrary, contentDescription = "YouTube") },
                    label = { Text("YouTube") }
                )
            }
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 16.dp)
        ) {
            // Samsung One UI Large Header
            Spacer(Modifier.height(12.dp))
            Text(
                text = "AI Auto Video Editor",
                fontSize = 28.sp,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onBackground
            )
            Text(
                text = "Studio v4.13.11 • One UI • Android 16",
                fontSize = 13.sp,
                color = OneUiBlue,
                fontWeight = FontWeight.SemiBold
            )
            Spacer(Modifier.height(14.dp))

            when (selectedTab) {
                0 -> StudioTab(
                    serverUrl = serverUrl,
                    onServerUrlChange = {
                        serverUrl = it
                        prefs.edit().putString("server_url", it).apply()
                    },
                    connectedCount = connectedCount,
                    statusMsg = statusMsg,
                    uploading = uploading,
                    onTestConnect = {
                        scope.launch {
                            StudioApi.pingAndRawCount(serverUrl)
                                .onSuccess {
                                    connectedCount = it
                                    statusMsg = "Connected • $it raw files ready"
                                }
                                .onFailure {
                                    connectedCount = null
                                    statusMsg = "Unreachable: ${it.localizedMessage}"
                                }
                        }
                    },
                    onUploadClips = { mediaPicker.launch("*/*") },
                    onStartPipeline = {
                        scope.launch {
                            StudioApi.startPipeline(serverUrl)
                                .onSuccess {
                                    statusMsg = "12-Stage Pipeline Started!"
                                    selectedTab = 1
                                }
                                .onFailure { statusMsg = "Start failed: ${it.localizedMessage}" }
                        }
                    },
                    onStopPipeline = {
                        scope.launch {
                            StudioApi.stopPipeline(serverUrl)
                            statusMsg = "Pipeline stop requested"
                        }
                    },
                    onResetVlogs = {
                        scope.launch {
                            StudioApi.resetVlogs(serverUrl)
                                .onSuccess { statusMsg = it }
                                .onFailure { statusMsg = "Reset failed: ${it.localizedMessage}" }
                        }
                    },
                )

                1 -> PipelineTab(
                    grids = grids,
                    activeGate = activeGate,
                    onApproveStage0 = { count ->
                        scope.launch {
                            StudioApi.approveStage0(serverUrl, count)
                            activeGate = null
                        }
                    },
                    onApproveStage3 = {
                        scope.launch {
                            StudioApi.approveStage3(serverUrl)
                            activeGate = null
                        }
                    },
                    onSubmitStage11 = { decision ->
                        scope.launch {
                            StudioApi.submitStage11(serverUrl, decision)
                            activeGate = null
                        }
                    },
                )

                2 -> YoutubeTab(
                    pack = ytPack,
                    onRefresh = {
                        scope.launch { StudioApi.fetchYoutubePack(serverUrl).onSuccess { ytPack = it } }
                    }
                )
            }
        }
    }
}

@Composable
fun OneUiCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 2.dp,
    ) {
        Column(modifier = Modifier.padding(18.dp), content = content)
    }
}

@Composable
fun StudioTab(
    serverUrl: String,
    onServerUrlChange: (String) -> Unit,
    connectedCount: Int?,
    statusMsg: String,
    uploading: Boolean,
    onTestConnect: () -> Unit,
    onUploadClips: () -> Unit,
    onStartPipeline: () -> Unit,
    onStopPipeline: () -> Unit,
    onResetVlogs: () -> Unit,
) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item {
            OneUiCard {
                Text("PC Studio Server", fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = serverUrl,
                    onValueChange = onServerUrlChange,
                    label = { Text("PC LAN URL (e.g. http://192.168.1.100:8000)") },
                    singleLine = true,
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Button(
                        onClick = onTestConnect,
                        shape = RoundedCornerShape(18.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = OneUiBlue)
                    ) {
                        Icon(Icons.Rounded.Wifi, contentDescription = null)
                        Spacer(Modifier.width(6.dp))
                        Text("Connect")
                    }
                    Text(
                        text = if (connectedCount != null) "ONLINE ($connectedCount files)" else "OFFLINE",
                        color = if (connectedCount != null) Color(0xFF22C55E) else Color(0xFFEF4444),
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(statusMsg, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }

        item {
            OneUiCard {
                Text("Galaxy M55 Media & Actions", fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Spacer(Modifier.height(12.dp))
                Button(
                    onClick = onUploadClips,
                    enabled = !uploading,
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = OneUiBlue)
                ) {
                    Icon(Icons.Rounded.CloudUpload, contentDescription = null)
                    Spacer(Modifier.width(8.dp))
                    Text(if (uploading) "Uploading..." else "Upload Videos & Photos from M55")
                }
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = onStartPipeline,
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF16A34A))
                ) {
                    Icon(Icons.Rounded.PlayArrow, contentDescription = null)
                    Spacer(Modifier.width(8.dp))
                    Text("Start 12-Stage Auto Edit")
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(
                        onClick = onStopPipeline,
                        shape = RoundedCornerShape(18.dp),
                        modifier = Modifier.weight(1f)
                    ) { Text("Stop") }
                    OutlinedButton(
                        onClick = onResetVlogs,
                        shape = RoundedCornerShape(18.dp),
                        modifier = Modifier.weight(1f)
                    ) { Text("Reset Vlog") }
                }
            }
        }
    }
}

@Composable
fun PipelineTab(
    grids: List<GridItem>,
    activeGate: GatePrompt?,
    onApproveStage0: (Int) -> Unit,
    onApproveStage3: () -> Unit,
    onSubmitStage11: (String) -> Unit,
) {
    var collageCount by remember(activeGate) { mutableIntStateOf(activeGate?.recommendedCount ?: 10) }

    LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (activeGate != null) {
            item {
                Surface(
                    shape = RoundedCornerShape(24.dp),
                    color = Color(0xFF1E293B),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(Modifier.padding(18.dp)) {
                        Text(activeGate.title, color = Color(0xFFFACC15), fontWeight = FontWeight.Bold, fontSize = 17.sp)
                        Spacer(Modifier.height(6.dp))
                        Text(activeGate.message, color = Color.White, fontSize = 13.sp)
                        Spacer(Modifier.height(12.dp))
                        when (activeGate.stage) {
                            "stage0" -> {
                                Text("Video Collages: $collageCount", color = Color(0xFF38BDF8), fontWeight = FontWeight.Bold)
                                Slider(
                                    value = collageCount.toFloat(),
                                    onValueChange = { collageCount = it.toInt() },
                                    valueRange = 0f..20f,
                                    steps = 19,
                                )
                                Button(onClick = { onApproveStage0(collageCount) }, shape = RoundedCornerShape(16.dp)) {
                                    Text("Approve & Continue")
                                }
                            }
                            "stage3" -> {
                                Button(onClick = onApproveStage3, shape = RoundedCornerShape(16.dp)) {
                                    Text("Approve All Retakes & Fillers")
                                }
                            }
                            "stage11" -> {
                                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                    Button(onClick = { onSubmitStage11("xml_srt") }, shape = RoundedCornerShape(16.dp)) {
                                        Text("Premiere XML + SRT")
                                    }
                                    OutlinedButton(onClick = { onSubmitStage11("render") }, shape = RoundedCornerShape(16.dp)) {
                                        Text("Render MP4")
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        items(grids) { g ->
            OneUiCard {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(g.title, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, modifier = Modifier.weight(1f))
                    Text("${g.progress}%", color = OneUiBlue, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                }
                Spacer(Modifier.height(6.dp))
                LinearProgressIndicator(
                    progress = { (g.progress.coerceIn(0, 100)) / 100f },
                    modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(4.dp)),
                    color = if (g.status == "completed") Color(0xFF22C55E) else OneUiBlue,
                )
                if (g.detail.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(g.detail, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
fun YoutubeTab(pack: YoutubePack, onRefresh: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    fun copyText(label: String, text: String) {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText(label, text))
        Toast.makeText(context, "$label copied!", Toast.LENGTH_SHORT).show()
    }

    LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("5 Thumbnails & Publish Pack", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                TextButton(onClick = onRefresh) { Text("Refresh") }
            }
        }

        items(pack.thumbnails) { thumb ->
            var bmp by remember(thumb.url) { mutableStateOf<Bitmap?>(null) }
            LaunchedEffect(thumb.url) { bmp = StudioApi.downloadBitmap(thumb.url) }
            OneUiCard {
                Text(thumb.style, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                Spacer(Modifier.height(8.dp))
                bmp?.let { b ->
                    Image(
                        bitmap = b.asImageBitmap(),
                        contentDescription = thumb.style,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(RoundedCornerShape(14.dp)),
                    )
                    Spacer(Modifier.height(8.dp))
                    Button(
                        onClick = {
                            scope.launch {
                                val ok = StudioApi.saveBitmapToGallery(context, b, thumb.filename)
                                Toast.makeText(context, if (ok) "Saved to M55 Gallery!" else "Save failed", Toast.LENGTH_SHORT).show()
                            }
                        },
                        shape = RoundedCornerShape(16.dp),
                    ) { Text("Save to M55 Gallery") }
                } ?: Box(
                    Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(Color(0xFF232328), RoundedCornerShape(14.dp)),
                    contentAlignment = Alignment.Center
                ) { Text("Loading...", color = Color.Gray) }
            }
        }

        if (pack.titles.isNotEmpty()) {
            item {
                OneUiCard {
                    Text("5 CTR-Friendly Titles", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                    Spacer(Modifier.height(8.dp))
                    pack.titles.forEachIndexed { idx, t ->
                        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("${idx + 1}. $t", fontSize = 13.sp, modifier = Modifier.weight(1f))
                            TextButton(onClick = { copyText("Title ${idx + 1}", t) }) { Text("Copy") }
                        }
                    }
                }
            }
        }

        if (pack.description.isNotBlank()) {
            item {
                OneUiCard {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        Text("YouTube Description", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        TextButton(onClick = { copyText("Description", pack.description) }) { Text("Copy") }
                    }
                    Text(pack.description, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }

        if (pack.youtubeTags.isNotBlank() || pack.hashtags.isNotBlank()) {
            item {
                OneUiCard {
                    if (pack.youtubeTags.isNotBlank()) {
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Text("YouTube Studio Tags", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                            TextButton(onClick = { copyText("Studio Tags", pack.youtubeTags) }) { Text("Copy") }
                        }
                        Text(pack.youtubeTags, fontSize = 12.sp, color = OneUiBlue)
                        Spacer(Modifier.height(10.dp))
                    }
                    if (pack.hashtags.isNotBlank()) {
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Text("Description Hashtags", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                            TextButton(onClick = { copyText("Hashtags", pack.hashtags) }) { Text("Copy") }
                        }
                        Text(pack.hashtags, fontSize = 12.sp, color = Color(0xFF22C55E))
                    }
                }
            }
        }
    }
}
