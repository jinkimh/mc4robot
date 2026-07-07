# MC4ROS2 Web Docker 배포

## 1) 실행

```bash
cd mc4ros2-web
docker compose up --build -d
```

- 프론트엔드: `http://localhost:8080`
- 백엔드 API(컨테이너 내부): `backend:8000` (nginx가 `/api`, `/ws` 프록시)

## 2) 중지/정리

```bash
cd mc4ros2-web
docker compose down
```

세션 데이터 볼륨까지 삭제:

```bash
docker compose down -v
```

## 3) 로그 확인

```bash
docker compose logs -f backend
docker compose logs -f frontend
```

## 4) 환경 변수 (옵션)

`mc4ros2-web/docker-compose.yml`의 `backend.environment`에서 조정:

- `SESSIONS_BASE_DIR`: 세션 아티팩트 저장 경로
- `CORS_ORIGINS`: 허용 오리진
- `ANTHROPIC_API_KEY`: LLM 기능 사용 시 추가

예시:

```yaml
environment:
  ANTHROPIC_API_KEY: "${ANTHROPIC_API_KEY}"
```

## 5) 주의사항

- 현재 `backend/Dockerfile`은 웹 백엔드 실행 기준입니다.
- Stage B/C/D를 실측 모드로 완전 사용하려면 컨테이너에 ROS2/LTTng/performance_test 런타임을 추가 설치해야 합니다.
- Real Evidence preflight는 `ros2`, `lttng`, `babeltrace2`, Python `tracetools_analysis`, `performance_report`를 확인합니다. 컨테이너에 해당 런타임이 없으면 실측 실행 전 preflight가 실패합니다.
- Docker 기본 구성은 웹 백엔드 검증과 데모 시드 흐름에 적합합니다. 실제 ROS2 tracing/performance 측정은 native ROS2 환경 또는 위 런타임을 확장한 이미지에서 실행하는 것을 권장합니다.
