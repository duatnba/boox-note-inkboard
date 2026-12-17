package com.inkboard.boox;

import android.content.Context;

import java.io.IOException;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.Socket;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;

import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * Provides TLS 1.2 + modern root CA certificates (ISRG Root X1/X2, DigiCert Global Root G2)
 * merged with the system TrustManager so Android 6.0.1 can securely connect to GitHub Pages.
 */
public final class ModernHttps {

    private static SSLSocketFactory cachedFactory;

    private ModernHttps() {}

    public static synchronized SSLSocketFactory getSocketFactory(Context context) throws Exception {
        if (cachedFactory != null) {
            return cachedFactory;
        }

        // 1. Load system default TrustManager
        TrustManagerFactory sysTmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        sysTmf.init((KeyStore) null);
        X509TrustManager sysTm = findX509TrustManager(sysTmf.getTrustManagers());

        // 2. Load bundled modern root CAs from res/raw/modern_roots.pem
        KeyStore customKs = KeyStore.getInstance(KeyStore.getDefaultType());
        customKs.load(null, null);

        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        try (InputStream is = context.getResources().openRawResource(R.raw.modern_roots)) {
            Collection<? extends Certificate> certs = cf.generateCertificates(is);
            int idx = 0;
            for (Certificate cert : certs) {
                customKs.setCertificateEntry("modern_root_" + (idx++), cert);
            }
        }

        TrustManagerFactory customTmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        customTmf.init(customKs);
        X509TrustManager customTm = findX509TrustManager(customTmf.getTrustManagers());

        // 3. Composite TrustManager: tries bundled modern roots first, then falls back to system roots
        X509TrustManager composite = new CompositeTrustManager(customTm, sysTm);

        SSLContext sslContext = SSLContext.getInstance("TLSv1.2");
        sslContext.init(null, new TrustManager[]{composite}, null);
        cachedFactory = new Tls12SocketFactory(sslContext.getSocketFactory());
        return cachedFactory;
    }

    private static X509TrustManager findX509TrustManager(TrustManager[] tms) {
        if (tms == null) return null;
        for (TrustManager tm : tms) {
            if (tm instanceof X509TrustManager) {
                return (X509TrustManager) tm;
            }
        }
        return null;
    }

    private static final class CompositeTrustManager implements X509TrustManager {
        private final X509TrustManager primary;
        private final X509TrustManager fallback;

        CompositeTrustManager(X509TrustManager primary, X509TrustManager fallback) {
            this.primary = primary;
            this.fallback = fallback;
        }

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            if (fallback != null) {
                fallback.checkClientTrusted(chain, authType);
            } else if (primary != null) {
                primary.checkClientTrusted(chain, authType);
            }
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            CertificateException primaryErr = null;
            if (primary != null) {
                try {
                    primary.checkServerTrusted(chain, authType);
                    return;
                } catch (CertificateException e) {
                    primaryErr = e;
                }
            }
            if (fallback != null) {
                try {
                    fallback.checkServerTrusted(chain, authType);
                    return;
                } catch (CertificateException e) {
                    if (primaryErr != null) {
                        throw primaryErr;
                    }
                    throw e;
                }
            }
            if (primaryErr != null) {
                throw primaryErr;
            }
            throw new CertificateException("No TrustManager available");
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            List<X509Certificate> all = new ArrayList<>();
            if (primary != null) all.addAll(Arrays.asList(primary.getAcceptedIssuers()));
            if (fallback != null) all.addAll(Arrays.asList(fallback.getAcceptedIssuers()));
            return all.toArray(new X509Certificate[0]);
        }
    }

    private static final class Tls12SocketFactory extends SSLSocketFactory {
        private static final String[] PROTOCOLS = new String[]{"TLSv1.2"};
        private final SSLSocketFactory delegate;

        Tls12SocketFactory(SSLSocketFactory delegate) {
            this.delegate = delegate;
        }

        @Override
        public String[] getDefaultCipherSuites() {
            return delegate.getDefaultCipherSuites();
        }

        @Override
        public String[] getSupportedCipherSuites() {
            return delegate.getSupportedCipherSuites();
        }

        @Override
        public Socket createSocket(Socket s, String host, int port, boolean autoClose) throws IOException {
            return patch(delegate.createSocket(s, host, port, autoClose));
        }

        @Override
        public Socket createSocket(String host, int port) throws IOException {
            return patch(delegate.createSocket(host, port));
        }

        @Override
        public Socket createSocket(String host, int port, InetAddress localHost, int localPort) throws IOException {
            return patch(delegate.createSocket(host, port, localHost, localPort));
        }

        @Override
        public Socket createSocket(InetAddress host, int port) throws IOException {
            return patch(delegate.createSocket(host, port));
        }

        @Override
        public Socket createSocket(InetAddress address, int port, InetAddress localAddress, int localPort) throws IOException {
            return patch(delegate.createSocket(address, port, localAddress, localPort));
        }

        private Socket patch(Socket socket) {
            if (socket instanceof SSLSocket) {
                ((SSLSocket) socket).setEnabledProtocols(PROTOCOLS);
            }
            return socket;
        }
    }
}
