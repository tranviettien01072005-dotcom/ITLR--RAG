from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
COMPOSE = (ROOT / 'DataLake/docker-compose.yaml').read_text()
HBA = (ROOT / 'DataLake/pg_hba.conf').read_text()
ENV = (ROOT / 'DataLake/env.example').read_text()
MINIO_DOCKERFILE = (ROOT / 'deploy/minio.Dockerfile').read_text()


def test_postgres_requires_authentication_and_is_loopback_only():
    assert 'trust' not in HBA.lower()
    assert '0.0.0.0/0' not in HBA
    assert '127.0.0.1:5432:5432' in COMPOSE
    assert 'POSTGRES_HOST_AUTH_METHOD=trust' not in ENV


def test_data_services_do_not_publish_unrestricted_host_ports():
    published = re.findall(r'^\s*- ["\']?([^"\'\n]+)["\']?$', COMPOSE, re.MULTILINE)
    assert all(not port.startswith('0.0.0.0:') for port in published)


def test_data_lake_example_has_no_known_default_credentials():
    for value in ('minio123', 'admin/admin', 'MYSQL_PASSWORD=admin', 'POSTGRES_PASSWORD=admin'):
        assert value not in ENV
    assert 'MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD:?set MINIO_ROOT_PASSWORD}' in COMPOSE
    assert 'MINIO_ROOT_USER: ${MINIO_ROOT_USER:?set MINIO_ROOT_USER}' in COMPOSE


def test_minio_source_download_is_checksum_verified():
    assert 'ADD https://' not in MINIO_DOCKERFILE
    assert 'sha256sum -c' in MINIO_DOCKERFILE


def test_compose_does_not_grant_host_control_or_root():
    assert 'docker.sock' not in COMPOSE
    assert 'privileged: true' not in COMPOSE
    assert not re.search(r'^\s*user:\s*["\']?root', COMPOSE, re.MULTILINE)
    assert 'root:admin' not in COMPOSE


def test_no_hardcoded_lake_secret_remains_in_tracked_files():
    lake = ROOT / 'DataLake'
    offenders = []
    for path in lake.rglob('*'):
        if not path.is_file() or path.suffix.lower() not in {'.py', '.yaml', '.yml', '.conf', '.sql', '.md', '.xml', '.properties', '.ipynb', '.json'}:
            continue
        text = path.read_text(errors='ignore')
        if re.search(r'minio123|password\s*=\s*["\']admin["\']|root:admin', text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_notebooks_are_valid_json():
    import json
    for path in (ROOT / 'DataLake/notebooks/work').glob('*.ipynb'):
        json.loads(path.read_text(encoding='utf-8'))


def test_comment_search_uses_parameterized_queries():
    page = (ROOT / 'DataLake/app/pages/1_📃Show_comments.py').read_text()
    assert "product_id = '%s'" not in page
    assert page.count('%s') >= 4
    assert 'cursor.execute(query)' not in page


def test_chatbot_generated_sql_is_read_only_and_bounded():
    page = (ROOT / 'DataLake/app/pages/3_👩‍💻Chatbot.py').read_text()
    boundary = (ROOT / 'DataLake/app/sql_safety.py').read_text()
    assert 'execute_readonly(db._engine, vars["query"])' in page
    assert 'START TRANSACTION READ ONLY' in boundary
    assert 'cursor.fetchmany(MAX_SQL_ROWS)' in boundary
    assert 'MYSQL_ROOT_USER' not in page


def test_lake_credentials_reach_trino_and_hive_without_literal_defaults():
    import yaml
    services = yaml.safe_load(COMPOSE)['services']
    assert 'MINIO_LAKE_USER' in services['trino']['environment']
    assert 'MINIO_LAKE_PASSWORD' in services['trino']['environment']
    xml = (ROOT / 'DataLake/docker_image/hive-metastore/metastore-site.xml').read_text()
    assert '<value>admin</value>' not in xml
    assert '${env.METASTORE_DB_PASSWORD}' in xml
    assert 'METASTORE_DB_PASSWORD' in services['hive-metastore']['environment']


def test_cdc_connector_renders_credentials_without_saving_secret(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'cdc_registration', ROOT / 'DataLake/cdc/register_connector.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv('MYSQL_CDC_USER', 'cdc_reader')
    monkeypatch.setenv('MYSQL_CDC_PASSWORD', 'fixture-secret-only')
    settings = module.connector_configuration()
    assert settings['config']['database.user'] == 'cdc_reader'
    assert settings['config']['database.password'] == 'fixture-secret-only'
    template = (ROOT / 'DataLake/cdc/register-mysql-connector.json').read_text()
    assert 'fixture-secret-only' not in template
