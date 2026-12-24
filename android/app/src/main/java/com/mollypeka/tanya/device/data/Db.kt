package com.mollypeka.tanya.device.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Update
import kotlinx.coroutines.flow.Flow

/**
 * Habilidade aprendida (ex.: "wallpaper/change_wallpaper").
 * passosJson = lista de ações semânticas (sem coordenadas fixas), no mesmo formato do agente.
 */
@Entity(tableName = "habilidades")
data class Habilidade(
    @PrimaryKey val caminho: String,            // ex.: whatsapp/send_message
    val nome: String,
    val objetivo: String,
    val apps: String = "",                       // pacotes, separados por vírgula
    val permissoes: String = "",
    val passosJson: String = "[]",
    val condicoesIniciais: String = "",
    val resultadoEsperado: String = "",
    val verificacao: String = "",
    val tratamentoErros: String = "",
    val parametros: String = "",                 // ex.: contato,texto
    val ultimaValidacao: Long = 0,
    val sucessos: Int = 0,
    val falhas: Int = 0,
    val precisaRevalidar: Boolean = false,
    val nativa: Boolean = false,                 // feita em código (não aprendida)
)

@Entity(tableName = "papeis")
data class PapelDeParede(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val arquivo: String,
    val origem: String = "",
    val estilo: String = "",
    val tela: String = "",                       // inicio | bloqueio | ambas
    val aplicadoEm: Long = 0,
    val favorito: Boolean = false,
    val largura: Int = 0,
    val altura: Int = 0,
)

@Entity(tableName = "tarefas")
data class RegistroTarefa(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val objetivo: String,
    val inicio: Long,
    val fim: Long = 0,
    val resultado: String = "",
    val sucesso: Boolean = false,
    val acoesJson: String = "[]",
)

@Entity(tableName = "rotinas")
data class Rotina(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val nome: String,
    val objetivo: String,                        // pedido em linguagem natural ou caminho de habilidade
    val hora: Int,
    val minuto: Int,
    val dias: String = "1234567",                // 1 = domingo ... 7 = sábado
    val ativa: Boolean = true,
    val ultimaExecucao: Long = 0,
)

@Dao
interface HabilidadeDao {
    @Query("SELECT * FROM habilidades ORDER BY caminho")
    fun todas(): Flow<List<Habilidade>>

    @Query("SELECT * FROM habilidades")
    suspend fun lista(): List<Habilidade>

    @Query("SELECT * FROM habilidades WHERE caminho = :caminho")
    suspend fun pegar(caminho: String): Habilidade?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun salvar(h: Habilidade)

    @Query("DELETE FROM habilidades WHERE caminho = :caminho")
    suspend fun apagar(caminho: String)
}

@Dao
interface PapelDao {
    @Query("SELECT * FROM papeis ORDER BY aplicadoEm DESC, id DESC")
    fun todos(): Flow<List<PapelDeParede>>

    @Query("SELECT * FROM papeis ORDER BY aplicadoEm DESC, id DESC LIMIT 50")
    suspend fun lista(): List<PapelDeParede>

    @Insert
    suspend fun inserir(p: PapelDeParede): Long

    @Update
    suspend fun atualizar(p: PapelDeParede)

    @Query("SELECT * FROM papeis WHERE id = :id")
    suspend fun pegar(id: Long): PapelDeParede?
}

@Dao
interface TarefaDao {
    @Insert
    suspend fun inserir(t: RegistroTarefa): Long

    @Update
    suspend fun atualizar(t: RegistroTarefa)

    @Query("SELECT * FROM tarefas ORDER BY inicio DESC LIMIT 30")
    fun recentes(): Flow<List<RegistroTarefa>>
}

@Dao
interface RotinaDao {
    @Query("SELECT * FROM rotinas ORDER BY hora, minuto")
    fun todas(): Flow<List<Rotina>>

    @Query("SELECT * FROM rotinas WHERE ativa = 1")
    suspend fun ativas(): List<Rotina>

    @Insert
    suspend fun inserir(r: Rotina): Long

    @Update
    suspend fun atualizar(r: Rotina)

    @Query("DELETE FROM rotinas WHERE id = :id")
    suspend fun apagar(id: Long)
}

@Database(
    entities = [Habilidade::class, PapelDeParede::class, RegistroTarefa::class, Rotina::class],
    version = 1,
    exportSchema = false,
)
abstract class AppDatabase : RoomDatabase() {
    abstract fun habilidades(): HabilidadeDao
    abstract fun papeis(): PapelDao
    abstract fun tarefas(): TarefaDao
    abstract fun rotinas(): RotinaDao

    companion object {
        @Volatile
        private var unico: AppDatabase? = null

        fun get(context: Context): AppDatabase = unico ?: synchronized(this) {
            unico ?: Room.databaseBuilder(context.applicationContext, AppDatabase::class.java, "tanya-device.db")
                .fallbackToDestructiveMigration()
                .build().also { unico = it }
        }
    }
}
