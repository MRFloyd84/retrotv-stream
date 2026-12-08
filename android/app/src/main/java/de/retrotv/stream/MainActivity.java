package de.retrotv.stream;
import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.net.Uri;
import android.view.View;
import android.view.ViewGroup;
import android.view.KeyEvent;
import android.webkit.*;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Toast;

public class MainActivity extends Activity {
    private WebView web; private FrameLayout root; private View full; private WebChromeClient.CustomViewCallback fullCallback; private String origin;
    private boolean trusted(Uri uri) { return uri != null && "https".equals(uri.getScheme()) && uri.getHost()!=null && origin!=null && origin.equals("https://"+uri.getHost()) && (uri.getPort()==-1||uri.getPort()==443) && uri.getUserInfo()==null; }
    private String validated(String text) { Uri uri=Uri.parse(text.trim()); String h=uri.getHost(); if(!"https".equals(uri.getScheme())||h==null||!h.matches("[a-zA-Z0-9.-]+\\.ts\\.net")||uri.getUserInfo()!=null||(uri.getPort()!=-1&&uri.getPort()!=443))return null; return "https://"+h; }
    @Override public void onCreate(Bundle b) {super.onCreate(b);root=new FrameLayout(this);setContentView(root);web=new WebView(this);root.addView(web,new FrameLayout.LayoutParams(-1,-1));WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);s.setMediaPlaybackRequiresUserGesture(false);CookieManager.getInstance().setAcceptCookie(true);CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);web.setWebViewClient(new WebViewClient(){@Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest r){return !trusted(r.getUrl());}@Override public void onReceivedError(WebView w,WebResourceRequest r,WebResourceError e){if(r.isForMainFrame())Toast.makeText(MainActivity.this,"Server nicht erreichbar. Tailscale-Verbindung prüfen.",Toast.LENGTH_LONG).show();}});web.setWebChromeClient(new WebChromeClient(){@Override public void onShowCustomView(View v,CustomViewCallback c){if(full!=null){c.onCustomViewHidden();return;}full=v;fullCallback=c;web.setVisibility(View.GONE);root.addView(v,new FrameLayout.LayoutParams(-1,-1));}@Override public void onHideCustomView(){leaveFull();}});origin=validated(getPreferences(0).getString("server",BuildConfig.DEFAULT_SERVER));if(origin==null)configure();else web.loadUrl(origin+"/");}
    private void configure(){EditText input=new EditText(this);input.setSingleLine(true);input.setHint("https://retrotv-mini.…ts.net");input.setInputType(17);if(origin!=null)input.setText(origin);AlertDialog dialog=new AlertDialog.Builder(this).setTitle("RetroTV Server · einmalige Einrichtung").setMessage("Tailscale verbinden und die private HTTPS-Adresse eintragen. Im Alltag reicht die RetroTV-Anmeldung.").setView(input).setPositiveButton("Verbinden",null).setNegativeButton("Abbrechen",(d,w)->{if(origin==null)finish();}).create();dialog.setOnShowListener(d->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String candidate=validated(input.getText().toString());if(candidate==null){input.setError("Gültige https://…ts.net-Adresse erforderlich");return;}origin=candidate;getPreferences(0).edit().putString("server",origin).apply();web.loadUrl(origin+"/");dialog.dismiss();}));dialog.show();input.requestFocus();}
    private void leaveFull(){if(full==null)return;root.removeView(full);full=null;web.setVisibility(View.VISIBLE);if(fullCallback!=null){fullCallback.onCustomViewHidden();fullCallback=null;}}
    @Override public void onBackPressed(){if(full!=null){leaveFull();return;}web.evaluateJavascript("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))",null);}
    @Override public boolean onKeyDown(int code,KeyEvent e){if(code==KeyEvent.KEYCODE_MENU){configure();return true;}return super.onKeyDown(code,e);}
    @Override protected void onPause(){CookieManager.getInstance().flush();super.onPause();}
    @Override protected void onDestroy(){web.destroy();super.onDestroy();}
}
