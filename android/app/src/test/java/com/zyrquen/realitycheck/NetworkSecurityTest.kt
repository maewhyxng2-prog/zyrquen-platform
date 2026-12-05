package com.zyrquen.realitycheck

import java.io.IOException
import javax.net.ssl.SSLHandshakeException
import kotlinx.coroutines.runBlocking
import okhttp3.TlsVersion
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HeldCertificate
import okhttp3.tls.HandshakeCertificates
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class NetworkSecurityTest {
    private fun selfSignedTlsServer(): MockWebServer {
        val certificate = HeldCertificate.Builder()
            .addSubjectAlternativeName("localhost")
            .build()
        val serverCertificates = HandshakeCertificates.Builder()
            .heldCertificate(certificate)
            .build()
        return MockWebServer().apply {
            useHttps(serverCertificates.sslSocketFactory(), false)
        }
    }

    @Test
    fun apiFactoryRestrictsConnectionsToTls13() {
        assertEquals(
            listOf(TlsVersion.TLS_1_3),
            ApiFactory.tls13OnlyConnectionSpec().tlsVersions
        )
    }

    @Test
    fun untrustedCertificateFailsClosed() {
        // The test server uses a self-signed certificate that is deliberately
        // not installed in the Android/JVM trust store used by OkHttp.
        val server = selfSignedTlsServer()
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"status":"ok"}"""))
        server.start()

        try {
            val api = ApiFactory.create(server.url("/").toString()) { null }
            val error = assertThrows(IOException::class.java) {
                runBlocking { api.livez() }
            }
            assertTrue(
                "Expected a TLS certificate validation failure, got $error",
                generateSequence<Throwable>(error) { it.cause }
                    .any { it is SSLHandshakeException }
            )
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun unreachableCloudHostFailsWithIOException() {
        val server = selfSignedTlsServer()
        server.start()
        val baseUrl = server.url("/").toString()
        server.shutdown()

        val api = ApiFactory.create(baseUrl) { null }
        assertThrows(IOException::class.java) {
            runBlocking { api.livez() }
        }
    }

    @Test
    fun rejectsNonHttpsCredentialBearingAndMalformedUrls() {
        assertThrows(IllegalArgumentException::class.java) {
            ApiFactory.create("http://cloud-core.example.com/") { null }
        }
        assertThrows(IllegalArgumentException::class.java) {
            ApiFactory.create("https://user:secret@cloud-core.example.com/") { null }
        }
        assertThrows(IllegalArgumentException::class.java) {
            ApiFactory.create("https://cloud-core.example.com") { null }
        }
        assertThrows(IllegalArgumentException::class.java) {
            ApiFactory.create("not-a-url") { null }
        }
    }
}
