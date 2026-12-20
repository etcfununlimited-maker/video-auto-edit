package com.anirban.autovideoeditor

import android.content.ContentResolver
import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedOutputStream
import java.io.DataOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

data class GridItem(
    val id: String,
    val title: String,
    val status: String,
    val progress: Int,
    val detail: String,
)

data class ThumbnailItem(
    val style: String,
    val filename: String,
    val url: String,
)

data class YoutubePack(
    val thumbnails: List<ThumbnailItem> = emptyList(),
    val titles: List<String> = emptyList(),
    val description: String = "",
    val hashtags: String = "",
    val youtubeTags: String = "",
)

data class GatePrompt(
    val stage: String,
    val title: String,
    val message: String,
    val recommendedCount: Int = 10,
)

object StudioApi {

    private fun cleanBase(baseUrl: String): String =
        baseUrl.trim().trimEnd('/').let { if (it.startsWith("http")) it else "http://$it" }

    private fun request(baseUrl: String, path: String, method: String = "GET", jsonBody: JSONObject? = null): String {
        val url = URL("${cleanBase(baseUrl)}$path")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 5000
            readTimeout = 15000
            if (jsonBody != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
            }
        }
        try {
            if (jsonBody != null) {
                conn.outputStream.use { it.write(jsonBody.toString().toByteArray(Charsets.UTF_8)) }
            }
            val stream = if (conn.responseCode in 200..299) conn.inputStream else conn.errorStream
            return stream?.bufferedReader()?.readText() ?: "{}"
        } finally {
            conn.disconnect()
        }
    }

    suspend fun pingAndRawCount(baseUrl: String): Result<Int> = withContext(Dispatchers.IO) {
        runCatching {
            val raw = JSONObject(request(baseUrl, "/api/raw-input/files"))
            raw.optJSONArray("files")?.length() ?: 0
        }
    }

    suspend fun uploadUri(baseUrl: String, resolver: ContentResolver, uri: Uri): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            var fileName = "m55_clip_${System.currentTimeMillis()}.mp4"
            resolver.query(uri, null, null, null, null)?.use { cursor ->
                val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (idx >= 0 && cursor.moveToFirst()) fileName = cursor.getString(idx)
            }
            val boundary = "----OneUIStudio${UUID.randomUUID()}"
            val url = URL("${cleanBase(baseUrl)}/api/raw-input/upload")
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                doOutput = true
                connectTimeout = 10000
                readTimeout = 120000
                setChunkedStreamingMode(64 * 1024)
                setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            }
            try {
                DataOutputStream(BufferedOutputStream(conn.outputStream)).use { out ->
                    out.writeBytes("--$boundary\r\n")
                    out.writeBytes("Content-Disposition: form-data; name=\"file\"; filename=\"$fileName\"\r\n")
                    out.writeBytes("Content-Type: application/octet-stream\r\n\r\n")
                    resolver.openInputStream(uri)?.use { input ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                        }
                    }
                    out.writeBytes("\r\n--$boundary--\r\n")
                    out.flush()
                }
                if (conn.responseCode !in 200..299) error("HTTP ${conn.responseCode}")
                fileName
            } finally {
                conn.disconnect()
            }
        }
    }

    suspend fun fetchGrids(baseUrl: String): Result<List<GridItem>> = withContext(Dispatchers.IO) {
        runCatching {
            val obj = JSONObject(request(baseUrl, "/api/grids"))
            val statuses = obj.optJSONObject("grid_statuses") ?: obj
            val list = mutableListOf<GridItem>()
            val keys = statuses.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                val item = statuses.optJSONObject(k) ?: continue
                list.add(
                    GridItem(
                        id = k,
                        title = item.optString("title", k),
                        status = item.optString("status", "pending"),
                        progress = item.optInt("progress", 0),
                        detail = item.optString("detail", ""),
                    )
                )
            }
            list
        }
    }

    suspend fun startPipeline(baseUrl: String): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val res = JSONObject(request(baseUrl, "/api/project/start-processing", "POST", JSONObject()))
            res.optString("status", "started")
        }
    }

    suspend fun stopPipeline(baseUrl: String): Result<String> = withContext(Dispatchers.IO) {
        runCatching { request(baseUrl, "/api/project/stop-processing", "POST", JSONObject()) }
    }

    suspend fun resetVlogs(baseUrl: String): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val res = JSONObject(request(baseUrl, "/api/project/reset-vlogs", "POST", JSONObject()))
            res.optString("message", "Reset complete")
        }
    }

    suspend fun fetchActiveGate(baseUrl: String): GatePrompt? = withContext(Dispatchers.IO) {
        runCatching {
            val s0 = JSONObject(request(baseUrl, "/api/pipeline/stage0-status"))
            if (s0.optBoolean("paused", false)) {
                val p = s0.optJSONObject("payload") ?: JSONObject()
                return@withContext GatePrompt(
                    stage = "stage0",
                    title = "Stage 0: Video Collage Plan",
                    message = p.optString("message", "Choose how many video collages to insert."),
                    recommendedCount = p.optInt("recommended_count", 10),
                )
            }
            val s3 = JSONObject(request(baseUrl, "/api/pipeline/stage3-status"))
            if (s3.optBoolean("paused", false)) {
                return@withContext GatePrompt(
                    stage = "stage3",
                    title = "Stage 3: Retakes & Fillers Review",
                    message = "Retakes, fillers & silences (>1s) detected. Tap Approve All to continue.",
                )
            }
            val s11 = JSONObject(request(baseUrl, "/api/pipeline/stage11-status"))
            if (s11.optBoolean("paused", false)) {
                return@withContext GatePrompt(
                    stage = "stage11",
                    title = "Stage 11: Final Export Format",
                    message = "Choose Premiere Pro XML + SRT or full MP4 render.",
                )
            }
            null
        }.getOrNull()
    }

    suspend fun approveStage0(baseUrl: String, count: Int): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val body = JSONObject().put("video_collage_count", count)
            request(baseUrl, "/api/pipeline/stage0-collage-decision", "POST", body)
        }
    }

    suspend fun approveStage3(baseUrl: String): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val body = JSONObject().put("action", "approve_all").put("approve_fillers", true)
            request(baseUrl, "/api/pipeline/stage3-decision", "POST", body)
        }
    }

    suspend fun submitStage11(baseUrl: String, decision: String): Result<String> = withContext(Dispatchers.IO) {
        runCatching {
            val body = JSONObject().put("decision", decision)
            request(baseUrl, "/api/pipeline/stage11-decision", "POST", body)
        }
    }

    suspend fun fetchYoutubePack(baseUrl: String): Result<YoutubePack> = withContext(Dispatchers.IO) {
        runCatching {
            val obj = JSONObject(request(baseUrl, "/api/youtube-pack"))
            val thumbsArr = obj.optJSONArray("thumbnails") ?: JSONArray()
            val thumbs = (0 until thumbsArr.length()).map { i ->
                val t = thumbsArr.getJSONObject(i)
                ThumbnailItem(
                    style = t.optString("style", "Thumbnail ${i + 1}"),
                    filename = t.optString("filename", "thumb_${i + 1}.jpg"),
                    url = "${cleanBase(baseUrl)}${t.optString("url", "")}",
                )
            }
            val titlesArr = obj.optJSONArray("titles") ?: JSONArray()
            val titles = (0 until titlesArr.length()).map { titlesArr.getString(it) }
            YoutubePack(
                thumbnails = thumbs,
                titles = titles,
                description = obj.optString("description", ""),
                hashtags = obj.optString("hashtags", ""),
                youtubeTags = obj.optString("youtube_tags", ""),
            )
        }
    }

    suspend fun downloadBitmap(imageUrl: String): Bitmap? = withContext(Dispatchers.IO) {
        runCatching {
            val conn = (URL(imageUrl).openConnection() as HttpURLConnection).apply {
                connectTimeout = 5000
                readTimeout = 10000
            }
            conn.inputStream.use { BitmapFactory.decodeStream(it) }
        }.getOrNull()
    }

    suspend fun saveBitmapToGallery(context: Context, bitmap: Bitmap, filename: String): Boolean = withContext(Dispatchers.IO) {
        runCatching {
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, filename)
                put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/AIAutoVideoEditor")
                }
            }
            val uri = context.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return@withContext false
            context.contentResolver.openOutputStream(uri)?.use { out ->
                bitmap.compress(Bitmap.CompressFormat.JPEG, 95, out)
            }
            true
        }.getOrDefault(false)
    }
}
