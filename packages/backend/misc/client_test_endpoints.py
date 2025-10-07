''' A sample client to interact with the endpoints in json_server.py. '''
# See this page for info on using Python to interact with websites using requests:
# https://www.freecodecamp.org/news/how-to-interact-with-web-services-using-python/
import requests
from simplejson.errors import JSONDecodeError


BASE_URL = 'http://localhost:8081'


def get_endpoint(endpoint:str):
    """Perform a GET on the given endpoint"""
    print(f'GET endpoint {endpoint}')
    response = requests.get(endpoint, timeout=10)
    if response.ok:
        try:
            print(f'  {response.json()}')
            return response.json()
        except JSONDecodeError:
            print(f'  Data len: {len(response.content)}')
            return response.content
        finally:
            print(f'  {response}')
    else:
        print(f'  Failed: {response}')


def patch_endpoint(endpoint:str, **kwargs):
    """Perform a PATCH on the given endpoint"""
    print(f'PATCH endpoint {endpoint}')
    timeout = 3
    if 'timeout' in kwargs:
        timeout = kwargs['timeout']
        del kwargs['timeout']
    response = requests.patch(endpoint, timeout=timeout, **kwargs)
    if response.ok:
        try:
            print(f'  {response.json()}')
            return response.json()
        except JSONDecodeError:
            print(f'  Data len: {len(response.content)}')
            return response.content
        finally:
            print(f'  {response}')
    else:
        print(f'  Failed: {response}')


sensors_endpoint = f'{BASE_URL}/sensors'
get_endpoint(sensors_endpoint)

#camera_endpoint = f'{BASE_URL}/camera'
#image = get_endpoint(camera_endpoint)
#if image is not None:
#    with open('image.gif', 'wb') as file:
#        file.write(image)

settings_endpoint = f'{BASE_URL}/settings'
settings = get_endpoint(settings_endpoint)

new_settings = {'gas_poi_threshold': 1 + settings['gas_poi_threshold']}
patch_endpoint(settings_endpoint, json=new_settings)

init_selftest_endpoint = f'{BASE_URL}/init_selftest'
init_selftest = get_endpoint(init_selftest_endpoint)
