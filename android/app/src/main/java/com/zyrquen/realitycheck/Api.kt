package com.zyrquen.realitycheck

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import okhttp3.ConnectionSpec
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.TlsVersion
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import java.util.concurrent.TimeUnit

data class LoginRequest(val email: String, val password: String)
data class LoginResponse(val access_token: String, val token_type: String)
data class LogoutResponse(val authenticated: Boolean, val revoked: Boolean)
data class HealthResponse(val status: String?, val service: String?)
data class UserResponse(val id: String, val email: String, val is_active: Boolean)
data class WorkflowListResponse(val items: List<Map<String, Any?>> = emptyList())
data class InferenceRequest(
    val prompt: String,
    val request_id: String,
    val max_tokens: Int = 256,
    val temperature: Double = 0.4,
    val top_k: Int = 0,
    val top_p: Double = 1.0
)
data class InferenceResponse(
    val status: String?,
    val provider: String?,
    val model_version: String?,
    val result: String?
)

interface RealityCheckApi {
    @POST("auth/login")
    suspend fun login(@Body body: LoginRequest): LoginResponse

    @GET("auth/me")
    suspend fun me(@Header("Authorization") authorization: String): UserResponse

    @POST("auth/logout")
    suspend fun logout(@Header("Authorization") authorization: String): LogoutResponse

    @GET("livez")
    suspend fun livez(): HealthResponse

    @GET("v1/workflows/runs")
    suspend fun workflows(@Header("Authorization") authorization: String): WorkflowListResponse

    @POST("v1/native-ai/infer")
    suspend fun infer(
        @Header("Authorization") authorization: String,
        @Body body: InferenceRequest
    ): InferenceResponse
}

class TokenStore(context: Context) {
    private val preferences = EncryptedSharedPreferences.create(
        context,
        "realitycheck_secure",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    fun read(): String? = preferences.getString("access_token", null)
    fun readBaseUrl(): String = preferences.getString("base_url", "").orEmpty()
    fun write(token: String, baseUrl: String) {
        preferences.edit()
            .putString("access_token", token)
            .putString("base_url", baseUrl)
            .apply()
    }
    fun clear() { preferences.edit().remove("access_token").remove("base_url").apply() }
}

object ApiFactory {
    internal fun tls13OnlyConnectionSpec(): ConnectionSpec =
        ConnectionSpec.Builder(ConnectionSpec.MODERN_TLS)
            .tlsVersions(TlsVersion.TLS_1_3)
            .build()

    fun create(baseUrl: String, token: () -> String?): RealityCheckApi {
        val parsedUrl = baseUrl.toHttpUrlOrNull()
            ?: throw IllegalArgumentException("API URL is malformed")
        require(parsedUrl.isHttps) { "API URL must use HTTPS" }
        require(parsedUrl.username.isEmpty() && parsedUrl.password.isEmpty()) {
            "API URL must not contain credentials"
        }
        require(parsedUrl.host.isNotBlank()) { "API URL must include a verified host" }
        require(baseUrl.endsWith("/")) { "API URL must end with /" }

        // Cloud Core connections must negotiate TLS 1.3. OkHttp's default
        // hostname verifier and trust manager remain enabled; do not install
        // permissive certificate or hostname-verification callbacks.
        val tls13Only = tls13OnlyConnectionSpec()
        val auth = Interceptor { chain ->
            val request = chain.request().newBuilder().apply {
                token()?.takeIf { it.isNotBlank() }?.let { header("Authorization", "Bearer $it") }
            }.build()
            chain.proceed(request)
        }
        val client = OkHttpClient.Builder()
            .connectionSpecs(listOf(tls13Only))
            .addInterceptor(auth)
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(130, TimeUnit.SECONDS)
            .callTimeout(140, TimeUnit.SECONDS)
            .build()
        return Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(RealityCheckApi::class.java)
    }
}
