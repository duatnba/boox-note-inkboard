package com.inkboard.boox;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.ArrayAdapter;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;

public class MainActivity extends Activity {

    private static final String PREFS_NAME = "inkboard_prefs";
    private static final String KEY_BASE_URL = "base_url";
    private static final String KEY_INTERVAL_MIN = "interval_min";
    private static final String KEY_QUIET_NIGHT = "quiet_night";
    private static final String KEY_KEEP_AWAKE = "keep_awake";
    private static final String KEY_LAST_SHA = "last_sha256";

    private static final String KOREADER_PKG = "org.koreader.launcher";
    private static final String LOCAL_FALLBACK_PATH = "/InkBoard/dashboard.png";

    private SharedPreferences prefs;
    private ImageView imageView;
    private TextView emptyHint;
    private LinearLayout toolbar;
    private TextView statusLabel;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private volatile boolean isFetching = false;

    private final Runnable scheduledRefresh = new Runnable() {
        @Override
        public void run() {
            int intervalMin = prefs.getInt(KEY_INTERVAL_MIN, 60);
            if (intervalMin > 0) {
                boolean quiet = prefs.getBoolean(KEY_QUIET_NIGHT, true);
                if (!quiet || !isQuietHour()) {
                    refreshDashboard(false);
                }
                handler.postDelayed(this, intervalMin * 60L * 1000L);
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);

        applyKeepAwake();
        buildUi();
        loadCachedImage();
    }

    @Override
    protected void onResume() {
        super.onResume();
        enterImmersiveMode();
        applyKeepAwake();
        scheduleNextRefresh();
        // Trigger a gentle check if URL is configured
        if (!getConfiguredUrl().isEmpty()) {
            refreshDashboard(false);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        handler.removeCallbacks(scheduledRefresh);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        handler.removeCallbacks(scheduledRefresh);
        executor.shutdownNow();
    }

    private void enterImmersiveMode() {
        View decor = getWindow().getDecorView();
        decor.setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        );
    }

    private void applyKeepAwake() {
        if (prefs.getBoolean(KEY_KEEP_AWAKE, true)) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    private void buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.WHITE);

        imageView = new ImageView(this);
        imageView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        imageView.setBackgroundColor(Color.WHITE);
        root.addView(imageView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));

        emptyHint = new TextView(this);
        emptyHint.setText("InkBoard 電子紙桌曆\n\n輕觸螢幕開啟工具列\n點「設定」輸入你的 GitHub Pages 網址\n或點「開啟 KOReader」開始閱讀");
        emptyHint.setTextColor(Color.BLACK);
        emptyHint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        emptyHint.setGravity(Gravity.CENTER);
        emptyHint.setPadding(dp(32), dp(32), dp(32), dp(32));
        root.addView(emptyHint, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));

        // High-contrast monochrome E-Ink toolbar (hidden by default)
        toolbar = new LinearLayout(this);
        toolbar.setOrientation(LinearLayout.VERTICAL);
        toolbar.setVisibility(View.GONE);
        GradientDrawable barBg = new GradientDrawable();
        barBg.setColor(Color.WHITE);
        barBg.setStroke(dp(2), Color.BLACK);
        barBg.setCornerRadius(dp(12));
        toolbar.setBackground(barBg);
        toolbar.setPadding(dp(16), dp(14), dp(16), dp(14));

        statusLabel = new TextView(this);
        statusLabel.setTextColor(Color.DKGRAY);
        statusLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        statusLabel.setGravity(Gravity.CENTER);
        statusLabel.setPadding(0, 0, 0, dp(10));
        statusLabel.setText("就緒");
        toolbar.addView(statusLabel);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setGravity(Gravity.CENTER);

        btnRow.addView(makeInkButton("開啟 KOReader", true, new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                toolbar.setVisibility(View.GONE);
                launchKoReader();
            }
        }));

        btnRow.addView(makeSpacer(dp(10)));

        btnRow.addView(makeInkButton("立即更新", false, new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                refreshDashboard(true);
            }
        }));

        btnRow.addView(makeSpacer(dp(10)));

        btnRow.addView(makeInkButton("設定", false, new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showSettingsDialog();
            }
        }));

        btnRow.addView(makeSpacer(dp(10)));

        btnRow.addView(makeInkButton("隱藏", false, new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                toolbar.setVisibility(View.GONE);
                enterImmersiveMode();
            }
        }));

        toolbar.addView(btnRow);

        FrameLayout.LayoutParams tbParams = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM
        );
        tbParams.setMargins(dp(20), dp(20), dp(20), dp(28));
        root.addView(toolbar, tbParams);

        imageView.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                toggleToolbar();
            }
        });
        emptyHint.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                toggleToolbar();
            }
        });

        setContentView(root);
    }

    private void toggleToolbar() {
        if (toolbar.getVisibility() == View.VISIBLE) {
            toolbar.setVisibility(View.GONE);
            enterImmersiveMode();
        } else {
            toolbar.setVisibility(View.VISIBLE);
        }
    }

    private Button makeInkButton(String label, boolean primary, View.OnClickListener listener) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setAllCaps(false);
        btn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        btn.setTypeface(Typeface.DEFAULT_BOLD);
        btn.setTextColor(primary ? Color.WHITE : Color.BLACK);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(primary ? Color.BLACK : Color.WHITE);
        bg.setStroke(dp(2), Color.BLACK);
        bg.setCornerRadius(dp(8));
        btn.setBackground(bg);
        btn.setPadding(dp(14), dp(10), dp(14), dp(10));
        btn.setOnClickListener(listener);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        btn.setLayoutParams(lp);
        return btn;
    }

    private View makeSpacer(int widthPx) {
        View v = new View(this);
        v.setLayoutParams(new LinearLayout.LayoutParams(widthPx, 1));
        return v;
    }

    private void launchKoReader() {
        Intent launch = getPackageManager().getLaunchIntentForPackage(KOREADER_PKG);
        if (launch != null) {
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(launch);
        } else {
            Toast.makeText(this, "找不到 KOReader，請確認已安裝", Toast.LENGTH_LONG).show();
        }
    }

    private File getInternalCacheFile() {
        return new File(getFilesDir(), "dashboard.png");
    }

    private File getExternalFallbackFile() {
        return new File(Environment.getExternalStorageDirectory(), LOCAL_FALLBACK_PATH);
    }

    private void loadCachedImage() {
        File target = getInternalCacheFile();
        if (!target.exists()) {
            File ext = getExternalFallbackFile();
            if (ext.exists()) {
                target = ext;
            }
        }
        if (target.exists()) {
            Bitmap bmp = BitmapFactory.decodeFile(target.getAbsolutePath());
            if (bmp != null) {
                imageView.setImageBitmap(bmp);
                emptyHint.setVisibility(View.GONE);
                String src = target.equals(getInternalCacheFile()) ? "雲端快取" : "本機預覽圖";
                statusLabel.setText("目前顯示：" + src);
                return;
            }
        }
        emptyHint.setVisibility(View.VISIBLE);
    }

    private String getConfiguredUrl() {
        return prefs.getString(KEY_BASE_URL, "").trim();
    }

    private boolean isQuietHour() {
        int hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
        return hour >= 0 && hour < 6;
    }

    private void scheduleNextRefresh() {
        handler.removeCallbacks(scheduledRefresh);
        int intervalMin = prefs.getInt(KEY_INTERVAL_MIN, 60);
        if (intervalMin > 0) {
            handler.postDelayed(scheduledRefresh, intervalMin * 60L * 1000L);
        }
    }

    private void refreshDashboard(final boolean force) {
        if (isFetching) return;
        final String baseUrl = getConfiguredUrl();

        if (baseUrl.isEmpty()) {
            // Reload local preview image if user hasn't configured GitHub Pages URL yet
            File ext = getExternalFallbackFile();
            if (ext.exists()) {
                Bitmap bmp = BitmapFactory.decodeFile(ext.getAbsolutePath());
                if (bmp != null) {
                    imageView.setImageBitmap(bmp);
                    emptyHint.setVisibility(View.GONE);
                    statusLabel.setText("已重新載入本機預覽圖（尚未設定 GitHub Pages 網址）");
                    if (force) {
                        Toast.makeText(this, "已重新載入本機預覽圖；請點「設定」填入 GitHub Pages 網址", Toast.LENGTH_SHORT).show();
                    }
                    return;
                }
            }
            if (force) {
                showSettingsDialog();
            }
            return;
        }

        isFetching = true;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                statusLabel.setText("連線更新中...");
            }
        });

        executor.execute(new Runnable() {
            @Override
            public void run() {
                try {
                    String cleanBase = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
                    String imageUrl;
                    String remoteSha = "";

                    if (cleanBase.toLowerCase(Locale.US).endsWith(".png")) {
                        imageUrl = cleanBase;
                    } else {
                        // Fetch manifest.json first to avoid downloading image if unchanged
                        String manifestUrl = cleanBase + "/manifest.json?t=" + System.currentTimeMillis();
                        try {
                            byte[] mBytes = httpGet(manifestUrl);
                            JSONObject json = new JSONObject(new String(mBytes, "UTF-8"));
                            remoteSha = json.optString("sha256", "");
                            String imgRel = json.optString("image", "dashboard.png");
                            imageUrl = cleanBase + "/" + imgRel + "?v=" + (remoteSha.isEmpty() ? System.currentTimeMillis() : remoteSha);

                            String lastSha = prefs.getString(KEY_LAST_SHA, "");
                            if (!force && !remoteSha.isEmpty() && remoteSha.equals(lastSha) && getInternalCacheFile().exists()) {
                                final String nowStr = timeNow();
                                runOnUiThread(new Runnable() {
                                    @Override
                                    public void run() {
                                        statusLabel.setText("已是最新（檢查於 " + nowStr + "）");
                                    }
                                });
                                return;
                            }
                        } catch (Exception ignored) {
                            imageUrl = cleanBase + "/dashboard.png?t=" + System.currentTimeMillis();
                        }
                    }

                    byte[] imgBytes = httpGet(imageUrl);
                    final Bitmap bmp = BitmapFactory.decodeByteArray(imgBytes, 0, imgBytes.length);
                    if (bmp == null) {
                        throw new RuntimeException("下載的資料不是有效的圖片檔");
                    }

                    File out = getInternalCacheFile();
                    try (FileOutputStream fos = new FileOutputStream(out)) {
                        fos.write(imgBytes);
                    }
                    if (!remoteSha.isEmpty()) {
                        prefs.edit().putString(KEY_LAST_SHA, remoteSha).apply();
                    }

                    final String nowStr = timeNow();
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            imageView.setImageBitmap(bmp);
                            emptyHint.setVisibility(View.GONE);
                            statusLabel.setText("已更新（" + nowStr + "）");
                            if (force) {
                                toolbar.setVisibility(View.GONE);
                                enterImmersiveMode();
                            }
                        }
                    });
                } catch (final Exception e) {
                    final String msg = e.getClass().getSimpleName() + ": " + e.getMessage();
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            statusLabel.setText("更新失敗：" + msg);
                            if (force) {
                                Toast.makeText(MainActivity.this, "更新失敗：" + msg, Toast.LENGTH_LONG).show();
                            }
                        }
                    });
                } finally {
                    isFetching = false;
                }
            }
        });
    }

    private byte[] httpGet(String urlStr) throws Exception {
        URL url = new URL(urlStr);
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        if (conn instanceof HttpsURLConnection) {
            ((HttpsURLConnection) conn).setSSLSocketFactory(ModernHttps.getSocketFactory(this));
        }
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(20000);
        conn.setInstanceFollowRedirects(true);
        conn.setRequestProperty("User-Agent", "BooxNote-InkBoard/1.0");
        conn.setRequestProperty("Cache-Control", "no-cache");

        int code = conn.getResponseCode();
        if (code < 200 || code >= 300) {
            throw new RuntimeException("HTTP " + code);
        }
        try (InputStream is = conn.getInputStream();
             ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        } finally {
            conn.disconnect();
        }
    }

    private void showSettingsDialog() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(16), dp(22), dp(8));

        TextView urlTitle = new TextView(this);
        urlTitle.setText("GitHub Pages 儀表板網址（不含結尾斜線）");
        urlTitle.setTextColor(Color.BLACK);
        urlTitle.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(urlTitle);

        final EditText urlInput = new EditText(this);
        urlInput.setHint("https://你的帳號.github.io/boox-note-inkboard");
        urlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        urlInput.setSingleLine(true);
        urlInput.setText(getConfiguredUrl());
        box.addView(urlInput);

        TextView intTitle = new TextView(this);
        intTitle.setText("\n自動更新頻率");
        intTitle.setTextColor(Color.BLACK);
        intTitle.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(intTitle);

        final int[] intervalValues = new int[]{30, 60, 120, 0};
        final String[] intervalLabels = new String[]{"每 30 分鐘", "每 60 分鐘（推薦）", "每 2 小時", "僅手動更新"};
        final Spinner spinner = new Spinner(this);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, intervalLabels);
        spinner.setAdapter(adapter);
        int savedInt = prefs.getInt(KEY_INTERVAL_MIN, 60);
        int selIdx = 1;
        for (int i = 0; i < intervalValues.length; i++) {
            if (intervalValues[i] == savedInt) {
                selIdx = i;
                break;
            }
        }
        spinner.setSelection(selIdx);
        box.addView(spinner);

        final CheckBox quietCheck = new CheckBox(this);
        quietCheck.setText("夜間免打擾（00:00 – 06:00 暫停自動抓取，省電）");
        quietCheck.setChecked(prefs.getBoolean(KEY_QUIET_NIGHT, true));
        box.addView(quietCheck);

        final CheckBox awakeCheck = new CheckBox(this);
        awakeCheck.setText("桌曆常亮模式（保持顯示不自動鎖屏）");
        awakeCheck.setChecked(prefs.getBoolean(KEY_KEEP_AWAKE, true));
        box.addView(awakeCheck);

        new AlertDialog.Builder(this)
                .setTitle("InkBoard 設定")
                .setView(box)
                .setPositiveButton("儲存並立即更新", new android.content.DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(android.content.DialogInterface dialog, int which) {
                        prefs.edit()
                                .putString(KEY_BASE_URL, urlInput.getText().toString().trim())
                                .putInt(KEY_INTERVAL_MIN, intervalValues[spinner.getSelectedItemPosition()])
                                .putBoolean(KEY_QUIET_NIGHT, quietCheck.isChecked())
                                .putBoolean(KEY_KEEP_AWAKE, awakeCheck.isChecked())
                                .apply();
                        applyKeepAwake();
                        scheduleNextRefresh();
                        refreshDashboard(true);
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private String timeNow() {
        return new SimpleDateFormat("HH:mm", Locale.TAIWAN).format(new Date());
    }

    private int dp(int value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics()
        ));
    }
}
