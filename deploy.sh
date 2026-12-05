cd Documents/aws
ssh -i .\adPlusKey.pem ubuntu@54.180.31.21 --- cmd에서 우분투 접속

#초기세팅
sudo apt install -y python3-venv
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
sudo ./venv/bin/playwright install-deps chromium && ./venv/bin/playwright install chromium

#한 번 실행해 보기
./venv/bin/python entry_watcher.py --once

#pm2 등록
nano ecosystem.config.js
pm2 start ecosystem.config.js && pm2 save

#작동확인로그
pm2 status && pm2 logs entry-watcher --lines 30