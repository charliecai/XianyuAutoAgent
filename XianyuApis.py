import time
import os
import re

import requests
from loguru import logger
from utils.xianyu_utils import generate_sign


class XianyuApis:
    """闲鱼 API 客户端，支持多账户独立 cookies 和日志标识。"""

    def __init__(self, cookies=None, account_id="default", cookie_env_key="COOKIES_STR"):
        """初始化闲鱼 API 客户端。

        Args:
            cookies: 可选的 cookies 字典，如 {"unb": "12345", "_m_h5_tk": "abc_123"}。
                     若提供则写入 session，否则需要外部设置。
            account_id: 账户标识，用于日志前缀和错误信息，默认 "default"。
            cookie_env_key: .env 文件中存储 cookies 的键名，默认 "COOKIES_STR"。
        """
        self.account_id = account_id
        self.cookie_env_key = cookie_env_key
        self.url = 'https://h5api.m.goofish.com/h5/mtop.taobao.idlemessage.pc.login.token/1.0/'
        self.session = requests.Session()
        self.session.headers.update({
            'accept': 'application/json',
            'accept-language': 'zh-CN,zh;q=0.9',
            'cache-control': 'no-cache',
            'origin': 'https://www.goofish.com',
            'pragma': 'no-cache',
            'priority': 'u=1, i',
            'referer': 'https://www.goofish.com/',
            'sec-ch-ua': '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"macOS"',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'same-site',
            'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36',
        })

        # 如果提供了 cookies 字典，写入 session
        if cookies is not None:
            self.session.cookies.update(cookies)

    def clear_duplicate_cookies(self):
        """清理重复的 cookies，去重后同步到 .env 文件。"""
        new_jar = requests.cookies.RequestsCookieJar()
        added_cookies = set()

        # 按照 cookies 列表的逆序遍历（最新的通常在后面）
        cookie_list = list(self.session.cookies)
        cookie_list.reverse()

        for cookie in cookie_list:
            if cookie.name not in added_cookies:
                new_jar.set_cookie(cookie)
                added_cookies.add(cookie.name)

        self.session.cookies = new_jar

        # 使用实例级 cookie_env_key 同步到 .env
        self.update_env_cookies()

    def update_env_cookies(self, env_key=None):
        """更新 .env 文件中指定键名的 cookies 字符串。

        Args:
            env_key: 可选，指定 .env 中的键名。默认使用 self.cookie_env_key。
        """
        env_key = env_key or self.cookie_env_key
        try:
            cookie_str = '; '.join([f"{cookie.name}={cookie.value}" for cookie in self.session.cookies])

            env_path = os.path.join(os.getcwd(), '.env')
            if not os.path.exists(env_path):
                logger.warning(f"[{self.account_id}] .env文件不存在，无法更新{env_key}")
                return

            with open(env_path, 'r', encoding='utf-8') as f:
                env_content = f.read()

            if f'{env_key}=' in env_content:
                new_env_content = re.sub(
                    rf'{re.escape(env_key)}=.*',
                    f'{env_key}={cookie_str}',
                    env_content
                )

                with open(env_path, 'w', encoding='utf-8') as f:
                    f.write(new_env_content)

                logger.debug(f"[{self.account_id}] 已更新.env文件中的{env_key}")
            else:
                logger.warning(f"[{self.account_id}] .env文件中未找到{env_key}配置项")
        except Exception as e:
            logger.warning(f"[{self.account_id}] 更新.env文件失败: {str(e)}")

    def hasLogin(self, retry_count=0):
        """调用 hasLogin.do 接口进行登录状态检查。"""
        if retry_count >= 2:
            logger.error(f"[{self.account_id}] Login检查失败，重试次数过多")
            return False

        try:
            url = 'https://passport.goofish.com/newlogin/hasLogin.do'
            params = {
                'appName': 'xianyu',
                'fromSite': '77'
            }
            data = {
                'hid': self.session.cookies.get('unb', ''),
                'ltl': 'true',
                'appName': 'xianyu',
                'appEntrance': 'web',
                '_csrf_token': self.session.cookies.get('XSRF-TOKEN', ''),
                'umidToken': '',
                'hsiz': self.session.cookies.get('cookie2', ''),
                'bizParams': 'taobaoBizLoginFrom=web',
                'mainPage': 'false',
                'isMobile': 'false',
                'lang': 'zh_CN',
                'returnUrl': '',
                'fromSite': '77',
                'isIframe': 'true',
                'documentReferer': 'https://www.goofish.com/',
                'defaultView': 'hasLogin',
                'umidTag': 'SERVER',
                'deviceId': self.session.cookies.get('cna', '')
            }

            response = self.session.post(url, params=params, data=data)
            res_json = response.json()

            if res_json.get('content', {}).get('success'):
                logger.debug(f"[{self.account_id}] Login成功")
                self.clear_duplicate_cookies()
                return True
            else:
                logger.warning(f"[{self.account_id}] Login失败: {res_json}")
                time.sleep(0.5)
                return self.hasLogin(retry_count + 1)

        except Exception as e:
            logger.error(f"[{self.account_id}] Login请求异常: {str(e)}")
            time.sleep(0.5)
            return self.hasLogin(retry_count + 1)

    def get_token(self, device_id, retry_count=0, login_attempted=False):
        """获取登录 token，自动处理重试和重新登录。

        Args:
            device_id: 设备标识。
            retry_count: 当前重试次数。
            login_attempted: 是否已尝试过重新登录。

        Returns:
            dict: Token API 响应。

        Raises:
            RuntimeError: Cookie 已完全失效，需要更新。
        """
        if retry_count >= 2:
            if login_attempted:
                logger.error(f"[{self.account_id}] 重新登录后仍无法获取token，Cookie已完全失效")
                raise RuntimeError(f"[{self.account_id}] Cookie已完全失效，需要更新")

            logger.warning(f"[{self.account_id}] 获取token失败，尝试重新登陆")
            if self.hasLogin():
                logger.info(f"[{self.account_id}] 重新登录成功，重新尝试获取token")
                return self.get_token(device_id, 0, login_attempted=True)
            else:
                logger.error(f"[{self.account_id}] 重新登录失败，Cookie已失效")
                raise RuntimeError(f"[{self.account_id}] Cookie已完全失效，需要更新")

        params = {
            'jsv': '2.7.2',
            'appKey': '34839810',
            't': str(int(time.time()) * 1000),
            'sign': '',
            'v': '1.0',
            'type': 'originaljson',
            'accountSite': 'xianyu',
            'dataType': 'json',
            'timeout': '20000',
            'api': 'mtop.taobao.idlemessage.pc.login.token',
            'sessionOption': 'AutoLoginOnly',
            'spm_cnt': 'a21ybx.im.0.0',
        }
        data_val = '{"appKey":"444e9908a51d1cb236a27862abc769c9","deviceId":"' + device_id + '"}'
        data = {
            'data': data_val,
        }

        token = self.session.cookies.get('_m_h5_tk', '').split('_')[0]

        sign = generate_sign(params['t'], token, data_val)
        params['sign'] = sign

        try:
            response = self.session.post('https://h5api.m.goofish.com/h5/mtop.taobao.idlemessage.pc.login.token/1.0/', params=params, data=data)
            res_json = response.json()

            if isinstance(res_json, dict):
                ret_value = res_json.get('ret', [])
                if not any('SUCCESS::调用成功' in ret for ret in ret_value):
                    # 检测风控/限流错误
                    error_msg = str(ret_value)
                    if 'RGV587_ERROR' in error_msg or '被挤爆啦' in error_msg:
                        logger.error(f"[{self.account_id}] 触发风控: {ret_value}")
                        logger.error(f"[{self.account_id}] 系统目前无法自动解决，请进入闲鱼网页版-点击消息-过滑块-复制最新的Cookie")

                        # 获取用户输入的新Cookie
                        print("\n" + "="*50)
                        new_cookie_str = input("请输入新的Cookie字符串 (复制浏览器中的完整cookie，直接回车则退出程序): ").strip()
                        print("="*50 + "\n")

                        if new_cookie_str:
                            try:
                                from http.cookies import SimpleCookie
                                cookie = SimpleCookie()
                                cookie.load(new_cookie_str)

                                self.session.cookies.clear()
                                for key, morsel in cookie.items():
                                    self.session.cookies.set(key, morsel.value, domain='.goofish.com')

                                logger.success(f"[{self.account_id}] Cookie已更新，正在尝试重连...")
                                self.update_env_cookies()

                                return self.get_token(device_id, 0, False)
                            except Exception as e:
                                logger.error(f"[{self.account_id}] Cookie解析失败: {e}")
                                raise RuntimeError(f"[{self.account_id}] Cookie解析失败: {e}")
                        else:
                            logger.info(f"[{self.account_id}] 用户取消输入，程序退出")
                            raise RuntimeError(f"[{self.account_id}] 用户取消输入Cookie，无法继续")

                    logger.warning(f"[{self.account_id}] Token API调用失败，错误信息: {ret_value}")
                    if 'Set-Cookie' in response.headers:
                        logger.debug(f"[{self.account_id}] 检测到Set-Cookie，更新cookie")
                        self.clear_duplicate_cookies()
                    time.sleep(0.5)
                    return self.get_token(device_id, retry_count + 1, login_attempted)
                else:
                    logger.info(f"[{self.account_id}] Token获取成功")
                    return res_json
            else:
                logger.error(f"[{self.account_id}] Token API返回格式异常: {res_json}")
                return self.get_token(device_id, retry_count + 1, login_attempted)

        except RuntimeError:
            raise
        except Exception as e:
            logger.error(f"[{self.account_id}] Token API请求异常: {str(e)}")
            time.sleep(0.5)
            return self.get_token(device_id, retry_count + 1, login_attempted)

    def get_item_info(self, item_id, retry_count=0):
        """获取商品信息，自动处理 token 失效的情况。

        Args:
            item_id: 商品 ID。
            retry_count: 当前重试次数。

        Returns:
            dict: 商品信息 API 响应，或包含 error 键的错误字典。
        """
        if retry_count >= 3:
            logger.error(f"[{self.account_id}] 获取商品信息失败，重试次数过多")
            return {"error": "获取商品信息失败，重试次数过多"}

        params = {
            'jsv': '2.7.2',
            'appKey': '34839810',
            't': str(int(time.time()) * 1000),
            'sign': '',
            'v': '1.0',
            'type': 'originaljson',
            'accountSite': 'xianyu',
            'dataType': 'json',
            'timeout': '20000',
            'api': 'mtop.taobao.idle.pc.detail',
            'sessionOption': 'AutoLoginOnly',
            'spm_cnt': 'a21ybx.im.0.0',
        }

        data_val = '{"itemId":"' + item_id + '"}'
        data = {
            'data': data_val,
        }

        token = self.session.cookies.get('_m_h5_tk', '').split('_')[0]

        sign = generate_sign(params['t'], token, data_val)
        params['sign'] = sign

        try:
            response = self.session.post(
                'https://h5api.m.goofish.com/h5/mtop.taobao.idle.pc.detail/1.0/',
                params=params,
                data=data
            )

            res_json = response.json()
            if isinstance(res_json, dict):
                ret_value = res_json.get('ret', [])
                if not any('SUCCESS::调用成功' in ret for ret in ret_value):
                    logger.warning(f"[{self.account_id}] 商品信息API调用失败，错误信息: {ret_value}")
                    if 'Set-Cookie' in response.headers:
                        logger.debug(f"[{self.account_id}] 检测到Set-Cookie，更新cookie")
                        self.clear_duplicate_cookies()
                    time.sleep(0.5)
                    return self.get_item_info(item_id, retry_count + 1)
                else:
                    logger.debug(f"[{self.account_id}] 商品信息获取成功: {item_id}")
                    return res_json
            else:
                logger.error(f"[{self.account_id}] 商品信息API返回格式异常: {res_json}")
                return self.get_item_info(item_id, retry_count + 1)

        except Exception as e:
            logger.error(f"[{self.account_id}] 商品信息API请求异常: {str(e)}")
            time.sleep(0.5)
            return self.get_item_info(item_id, retry_count + 1)
