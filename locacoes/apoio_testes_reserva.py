import hashlib
import json
import time
import uuid


def pacote(client, url, dados, idade=0):
    ctx = client.get(url).context['protecao_reserva']
    campos = {k: str(v) for k, v in dados.items() if v is not None}
    comando = json.dumps(dict(campos=campos, versao=ctx['versao'], criado=int((time.time()-idade)*1000)))
    return dict(ambito=ctx['ambito'], uuid=str(uuid.uuid4()), dispositivo=str(uuid.uuid4()),
                comando=comando, hash=hashlib.sha256(comando.encode()).hexdigest())


def enviar(client, url, dados):
    return client.post(url, pacote(client, url, dados), HTTP_X_RESERVA='gravar')
