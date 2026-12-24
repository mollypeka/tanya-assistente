package com.mollypeka.tanya.device.wallpaper

import android.app.Activity
import android.app.WallpaperManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.data.PapelDeParede
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** Papel de parede: obter a imagem por meios permitidos, conferir qualidade, aplicar e VERIFICAR. */
object Papel {

    data class Resultado(val ok: Boolean, val mensagem: String, val arquivo: File? = null)

    fun pastaCandidatas(c: Context) = File(c.filesDir, "candidatas").apply { mkdirs() }
    private fun pastaAplicadas(c: Context) = File(c.filesDir, "papeis").apply { mkdirs() }

    fun candidatas(c: Context): List<File> =
        pastaCandidatas(c).listFiles()?.filter { it.length() > 0 }?.sortedByDescending { it.lastModified() } ?: emptyList()

    /** Baixa uma imagem de um link direto ou da página compartilhada (usa a imagem de capa pública, og:image). */
    suspend fun baixar(c: Context, url: String): File? = withContext(Dispatchers.IO) {
        try {
            var alvo = url.trim()
            var con = abrir(alvo)
            var tipo = con.contentType ?: ""
            if (!tipo.startsWith("image/")) {
                val html = con.inputStream.bufferedReader().use { it.readText() }
                con.disconnect()
                val m = Regex("<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)", RegexOption.IGNORE_CASE)
                    .find(html) ?: Regex("<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+property=[\"']og:image", RegexOption.IGNORE_CASE)
                    .find(html) ?: return@withContext null
                alvo = m.groupValues[1].replace("&amp;", "&")
                con = abrir(alvo)
                tipo = con.contentType ?: ""
                if (!tipo.startsWith("image/")) return@withContext null
            }
            val arq = File(pastaCandidatas(c), "img_${System.currentTimeMillis()}.jpg")
            con.inputStream.use { ent -> arq.outputStream().use { ent.copyTo(it) } }
            con.disconnect()
            arq
        } catch (e: Exception) {
            null
        }
    }

    private fun abrir(url: String): HttpURLConnection {
        val con = URL(url).openConnection() as HttpURLConnection
        con.instanceFollowRedirects = true
        con.connectTimeout = 15_000
        con.readTimeout = 30_000
        con.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) TanyaDevice/1.0")
        return con
    }

    fun copiarDeUri(c: Context, uri: Uri): File? = try {
        val arq = File(pastaCandidatas(c), "img_${System.currentTimeMillis()}.jpg")
        c.contentResolver.openInputStream(uri)?.use { ent -> arq.outputStream().use { ent.copyTo(it) } }
        if (arq.length() > 0) arq else null
    } catch (e: Exception) {
        null
    }

    /** Confere se a imagem serve para a tela (tamanho mínimo e proporção). */
    fun qualidade(c: Context, arq: File): Pair<Boolean, String> {
        val op = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(arq.path, op)
        if (op.outWidth <= 0) return false to "o arquivo não é uma imagem válida"
        val m = c.resources.displayMetrics
        val telaMenor = minOf(m.widthPixels, m.heightPixels)
        val imgMenor = minOf(op.outWidth, op.outHeight)
        if (imgMenor < telaMenor * 0.45) return false to "resolução baixa (${op.outWidth}x${op.outHeight}); vai ficar borrada"
        val retrato = op.outHeight >= op.outWidth
        return true to "${op.outWidth}x${op.outHeight}" + if (!retrato) " (deitada: vou recortar o centro)" else ""
    }

    /** Recorta o centro na proporção da tela e reduz para o tamanho da tela. */
    private fun preparar(c: Context, arq: File): Bitmap? {
        val m = c.resources.displayMetrics
        val tw = minOf(m.widthPixels, m.heightPixels)
        val th = maxOf(m.widthPixels, m.heightPixels)
        val op = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(arq.path, op)
        var amostra = 1
        while (op.outWidth / (amostra * 2) >= tw && op.outHeight / (amostra * 2) >= th) amostra *= 2
        val bmp = BitmapFactory.decodeFile(arq.path, BitmapFactory.Options().apply { inSampleSize = amostra }) ?: return null
        val alvo = tw.toFloat() / th
        val atual = bmp.width.toFloat() / bmp.height
        val recorte = if (atual > alvo) {
            val w = (bmp.height * alvo).toInt()
            Bitmap.createBitmap(bmp, (bmp.width - w) / 2, 0, w, bmp.height)
        } else {
            val h = (bmp.width / alvo).toInt()
            Bitmap.createBitmap(bmp, 0, (bmp.height - h) / 2, bmp.width, h)
        }
        return if (recorte.width > tw) Bitmap.createScaledBitmap(recorte, tw, th, true) else recorte
    }

    /** tela: inicio | bloqueio | ambas. Só diz que deu certo se o Android confirmar a troca. */
    suspend fun aplicar(c: Context, arq: File, tela: String, estilo: String = "", origem: String = ""): Resultado =
        withContext(Dispatchers.IO) {
            val (boa, info) = qualidade(c, arq)
            if (!boa) return@withContext Resultado(false, "Não apliquei: $info.")
            val wm = WallpaperManager.getInstance(c)
            val flags = when (tela.lowercase().trim()) {
                "inicio", "início", "home", "system" -> WallpaperManager.FLAG_SYSTEM
                "bloqueio", "lock" -> WallpaperManager.FLAG_LOCK
                else -> WallpaperManager.FLAG_SYSTEM or WallpaperManager.FLAG_LOCK
            }
            val antesSys = wm.getWallpaperId(WallpaperManager.FLAG_SYSTEM)
            val antesLock = wm.getWallpaperId(WallpaperManager.FLAG_LOCK)
            val bmp = preparar(c, arq) ?: return@withContext Resultado(false, "Não consegui abrir a imagem.")
            try {
                wm.setBitmap(bmp, null, true, flags)
            } catch (e: Exception) {
                return@withContext Resultado(false, "O Android recusou: ${e.message}")
            }
            // verificação: o id do papel de parede tem que mudar
            val mudouSys = flags and WallpaperManager.FLAG_SYSTEM == 0 || wm.getWallpaperId(WallpaperManager.FLAG_SYSTEM) != antesSys
            val mudouLock = flags and WallpaperManager.FLAG_LOCK == 0 || wm.getWallpaperId(WallpaperManager.FLAG_LOCK) != antesLock
            if (!(mudouSys && mudouLock)) {
                return@withContext Resultado(false, "Mandei aplicar, mas o Android não confirmou a troca.")
            }
            val destino = File(pastaAplicadas(c), "papel_${System.currentTimeMillis()}.jpg")
            arq.copyTo(destino, overwrite = true)
            TanyaApp.instance.db.papeis().inserir(PapelDeParede(arquivo = destino.path, origem = origem, estilo = estilo,
                tela = tela, aplicadoEm = System.currentTimeMillis(), largura = bmp.width, altura = bmp.height))
            val onde = when {
                flags == WallpaperManager.FLAG_SYSTEM -> "tela inicial"
                flags == WallpaperManager.FLAG_LOCK -> "tela de bloqueio"
                else -> "tela inicial e de bloqueio"
            }
            Resultado(true, "Papel de parede trocado na $onde e confirmado pelo Android ($info).", destino)
        }

    /** Estilos que você mais usa (para sugerir). */
    suspend fun estilosPreferidos(): List<String> =
        TanyaApp.instance.db.papeis().lista().map { it.estilo }.filter { it.isNotBlank() }
            .groupingBy { it }.eachCount().entries.sortedByDescending { it.value }.map { it.key }.take(5)
}

/** "Compartilhar > Mandar para a Tanya": guarda a imagem (ou o link) como opção de papel de parede. */
class ShareReceiverActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val intent = intent
        val app = applicationContext
        if (intent?.action == Intent.ACTION_SEND) {
            val tipo = intent.type ?: ""
            if (tipo.startsWith("image/")) {
                @Suppress("DEPRECATION")
                val uri: Uri? = intent.getParcelableExtra(Intent.EXTRA_STREAM)
                val arq = uri?.let { Papel.copiarDeUri(app, it) }
                Toast.makeText(app, if (arq != null) "Imagem guardada nas opções da Tanya" else "Não consegui pegar a imagem",
                    Toast.LENGTH_SHORT).show()
                arq?.let { TanyaApp.instance.runner.novaCandidata(it) }
            } else {
                val texto = intent.getStringExtra(Intent.EXTRA_TEXT) ?: ""
                val url = Regex("https?://\\S+").find(texto)?.value
                if (url != null) {
                    Toast.makeText(app, "Pegando a imagem do link...", Toast.LENGTH_SHORT).show()
                    CoroutineScope(Dispatchers.Main).launch {
                        val arq = Papel.baixar(app, url)
                        Toast.makeText(app, if (arq != null) "Imagem guardada nas opções da Tanya"
                        else "Esse link não tem imagem pública", Toast.LENGTH_SHORT).show()
                        arq?.let { TanyaApp.instance.runner.novaCandidata(it) }
                    }
                }
            }
        }
        finish()
    }
}
