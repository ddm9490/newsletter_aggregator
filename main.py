import base64
import os
import gradio as ui  # gr 대신 명시적 ui 네이밍 사용 (Gradio 규칙 준수)
import gradio as gr
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# UI 갱신용 함수
def show_newsletter_content(selected_title, data_state):
    # 중요: 선택이 해제되어 None이거나 빈 값일 때는 아무것도 하지 않고 기존 뷰어 상태 유지
    if not selected_title or selected_title == "뉴스레터가 없습니다.":
        return gr.update() 
    
    for msg in data_state:
        combined_title = f"[{msg['sender']}] {msg['subject']}"
        if combined_title == selected_title:
            escaped_html = msg["html"].replace('"', '&quot;')
            iframe_html = f"""
            <iframe srcdoc="{escaped_html}" style="width: 100%; height: 750px; border: none; background-color: white; border-radius: 8px;"></iframe>
            """
            return iframe_html
            
    return "<div style='padding:20px;'>메일을 찾을 수 없습니다.</div>"

def get_gmail_service():
    """OAuth 2.0 토큰 기반으로 Gmail API 서비스 객체 생성"""
    try:
        creds = Credentials.from_authorized_user_file('token.json', ['https://www.googleapis.com/auth/gmail.readonly'])
        service = build('gmail', 'v1', credentials=creds)
        return service
    except Exception as e:
        print(f"Gmail 인증 실패: {e}")
        return None

def fetch_newsletter_emails(label_query):
    """지정한 라벨 조건의 메일을 가져와 딕셔너리 리스트로 반환"""
    service = get_gmail_service()
    if not service:
        return []
        
    query = f'label:{label_query}'
    
    try:
        results = service.users().messages().list(userId='me', q=query, maxResults=20).execute()
        messages = results.get('messages', [])
        
        if not messages:
            return []
            
        newsletter_list = []
        
        for msg in messages:
            msg_detail = service.users().messages().get(userId='me', id=msg['id'], format='full').execute()
            
            headers = msg_detail['payload']['headers']
            subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'), '제목 없음')
            sender = next((h['value'] for h in headers if h['name'].lower() == 'from'), '알 수 없음')
            date = next((h['value'] for h in headers if h['name'].lower() == 'date'), '')
            
            if " <" in sender:
                sender = sender.split(" <")[0].replace('"', '')
            
            def extract_html(parts):
                for part in parts:
                    mime_type = part.get('mimeType')
                    body_data = part.get('body', {}).get('data')
                    if mime_type == 'text/html' and body_data:
                        return base64.urlsafe_b64decode(body_data).decode('utf-8', errors='ignore')
                    elif 'parts' in part:
                        res = extract_html(part['parts'])
                        if res: return res
                return ""

            payload = msg_detail.get('payload', {})
            if 'parts' in payload:
                html_body = extract_html(payload['parts'])
            else:
                body_data = payload.get('body', {}).get('data')
                html_body = base64.urlsafe_b64decode(body_data).decode('utf-8', errors='ignore') if body_data else ""
            
            newsletter_list.append({
                "id": msg['id'],
                "subject": subject,
                "sender": sender,
                "date": date,
                "html": html_body
            })
            
        return newsletter_list
    except Exception as e:
        print(f"메일 가져오기 오류: {e}")
        return []


INITIAL_DATA = fetch_newsletter_emails("뉴스레터")
SUMMARY_INITIAL_DATA = fetch_newsletter_emails("뉴스레터-요약")

def load_initial_choices(initial_data):
    if not initial_data:
        return ["뉴스레터가 없습니다."]
    return [f"[{msg['sender']}] {msg['subject']}" for msg in initial_data]


def refresh_data():
    new_data = fetch_newsletter_emails("뉴스레터")
    summary_data = fetch_newsletter_emails("뉴스레터-요약")

    new_choices = [f"[{msg['sender']}] {msg['subject']}" for msg in new_data] if new_data else ["뉴스레터가 없습니다."]
    summary_choices = [f"[{msg['sender']}] {msg['subject']}" for msg in summary_data] if summary_data else ["뉴스레터가 없습니다."]
    
    # 동기화 시 드롭다운 목록을 갱신하고 선택 상태 및 본문을 깔끔하게 비워줍니다.
    return (
        gr.update(choices=new_choices, value=None), 
        gr.update(choices=summary_choices, value=None), 
        "<div style='padding:20px; text-align:center; color:#888;'>뉴스레터를 선택해주세요.</div>", 
        new_data, 
        summary_data
    )


# 💡 상호 배타적 단일 선택을 유지하기 위한 헬퍼 함수
def on_email_select(selected, data_state):
    if not selected:
        return gr.update(), gr.update()
    html = show_newsletter_content(selected, data_state)
    return html, gr.update(value=None)  # 상대방 드롭다운의 선택을 해제(None)

def on_summary_select(selected, summary_data_state):
    if not selected:
        return gr.update(), gr.update()
    html = show_newsletter_content(selected, summary_data_state)
    return html, gr.update(value=None)  # 상대방 드롭다운의 선택을 해제(None)


with gr.Blocks(title="뉴스레터 대시보드 ☕") as demo:
    
    data_store = gr.State(INITIAL_DATA)
    summary_data_store = gr.State(SUMMARY_INITIAL_DATA)
    
    gr.Markdown("# 📬 나만의 뉴스레터 모아보기 대시보드")
    
    with gr.Sidebar(label="메뉴 및 목록", open=True):
        refresh_btn = gr.Button("🔄 뉴스레터 동기화 (새로고침)", variant="secondary")
        gr.HTML("<div style='margin-bottom: 15px;'></div>") # 살짝 공백 주기
        
        choices = load_initial_choices(INITIAL_DATA)
        summary_choices = load_initial_choices(SUMMARY_INITIAL_DATA)

        # 🔥 [대안 2 적용] 탭을 활용해 영역을 나눈 뒤 드롭다운을 배치합니다.
        with gr.Tabs():
            with gr.Tab("📬 일반 메일"):
                email_selector = gr.Dropdown(
                    choices=choices,
                    value=None,
                    label="최근 20개 뉴스레터 목록",
                    interactive=True
                )
                
            with gr.Tab("☕ AI 요약"):
                summary_selector = gr.Dropdown(
                    choices=summary_choices,
                    value=None,
                    label="최근 20개 요약본 목록",
                    interactive=True
                )
        
    with gr.Column():
        content_viewer = gr.HTML(
            value="<div style='padding:20px;'>뉴스레터를 선택해주세요.</div>",
            label="뉴스레터 본문"
        )

    # 📥 상호 연동 이벤트 매핑 (탭을 넘나들며 서로의 드롭다운을 초기화)
    email_selector.change(
        fn=on_email_select,
        inputs=[email_selector, data_store],
        outputs=[content_viewer, summary_selector]
    )

    summary_selector.change(
        fn=on_summary_select,
        inputs=[summary_selector, summary_data_store],
        outputs=[content_viewer, email_selector]
    )
    
    refresh_btn.click(
        fn=refresh_data,
        inputs=[],
        outputs=[email_selector, summary_selector, content_viewer, data_store, summary_data_store]
    )

if __name__ == "__main__":
    # Render가 지정해주는 포트가 있으면 그걸 쓰고, 없으면 기본 7860 포트를 씁니다.
    server_port = int(os.environ.get("PORT", 7860))
    
    try:
        my_user = os.environ.get("DASHBOARD_USER")
        my_pass = os.environ.get("DASHBOARD_PASS") # 환경변수 없을 때 예비용
    except Exception as e:
        print(f"오류 발생 : {e}")

    # 1번 경고 해결(theme 이사) + 2번 포트 에러 해결(server_name, port 지정)
    demo.launch(
        server_name="0.0.0.0", 
        server_port=server_port,
        theme=gr.themes.Default(primary_hue="indigo", secondary_hue="slate"),
        auth=(my_user,my_pass),
        auth_message="뉴스레터 대시보드 접근을 위해 로그인하세요. ☕"
    )