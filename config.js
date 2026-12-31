/* ============================================================
   사이트 설정 (로그인 설정은 이 파일만 고치면 됩니다)
   ------------------------------------------------------------
   Supabase 프로젝트: local-ai-chat  (ref: cthdopxxgygcyhubmkjj)
     supabaseUrl     : https://cthdopxxgygcyhubmkjj.supabase.co
     supabaseAnonKey : publishable key — 브라우저에 공개해도 되는 키입니다.

   지금 상태: GitHub 로그인 켜짐 (githubLoginReady: true).
     · GitHub OAuth App (Local AI Chat)
       - Homepage URL              : https://local-ai-chat-quabo14s-projects.vercel.app
       - Authorization callback URL: https://cthdopxxgygcyhubmkjj.supabase.co/auth/v1/callback
     · Supabase → Authentication → Sign In / Providers → GitHub: Enabled
     · Supabase → Authentication → URL Configuration
       - Site URL     : https://local-ai-chat-quabo14s-projects.vercel.app
       - Redirect URLs: https://local-ai-chat-quabo14s-projects.vercel.app , http://127.0.0.1:8765
     · Google OAuth 클라이언트는 아직 등록하지 않았습니다 (googleLoginReady: false).
       나중에 켤 때는 Google Cloud Console 에서 OAuth 2.0 클라이언트를 만들어
       승인된 리디렉션 URI 에 위 callback 주소를 넣고, Supabase → Authentication →
       Sign In / Providers → Google 에 Client ID·Secret 을 넣은 뒤
       googleLoginReady 를 true 로 바꾸면 됩니다.

   대화는 로그인 없이(게스트 모드)도 항상 이 브라우저(localStorage)에만 저장됩니다.
   ※ 다른 사이트에 이 앱을 셀프 호스팅해도 됩니다. 그때는 supabaseUrl /
     supabaseAnonKey 를 자기 Supabase 프로젝트 값으로 바꾸고,
     Redirect URLs 에 자기 사이트 주소를 추가하세요.
   ============================================================ */
window.LOCAL_AI_CHAT_CONFIG = {
  supabaseUrl: 'https://cthdopxxgygcyhubmkjj.supabase.co',
  supabaseAnonKey: 'sb_publishable_XnHnOm7ZU495m19M43ND4g_2a1FKEBh',
  githubLoginReady: true,
  googleLoginReady: false
};
