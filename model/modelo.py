import re
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import numpy as np
import ollama


class Modelo:

    def __init__(self):
        self.modelo = ""
        self.embedding_model = "nomic-embed-text"
        self.ultima_metrica = {}
        self.ultimo_contexto_stats = {}
        self._info_cache = {}

    def set_modelo(self, modelo):
        self.modelo = modelo

    def deletar(self, modelo):
        try:
            ollama.delete(modelo)
            return True
        except Exception as e:
            print(f"ERRO! Modelo.deletar {e}")
            return False

    def unload_model(self):
        try:
            ollama.generate(
                model=self.modelo,
                prompt="",
                keep_alive=0
            )
            return True
        except Exception as e:
            print(e)
            return False

    def pull(self, modelo):
        try:
            ollama.pull(modelo)
            return True
        except Exception as e:
            print(f"ERRO! Modelo.pull {e}")
            return False

    def listar_nome_modelos(self):
        lista = []
        try:
            response = ollama.list()
            for modelo in response.models:
                lista.append(modelo.model)
            return lista
        except Exception as e:
            print(f"ERRO! Modelo.listar_nome_modelos {e}")
            return []

    def obter_max_retry_sintaxe(self) -> int:
        nome = str(self.modelo or "").lower()
        match = re.search(r"(\d+(?:\.\d+)?)b", nome)
        if not match:
            return 1

        try:
            tamanho_b = float(match.group(1))
        except Exception:
            return 1

        return 2 if tamanho_b <= 3.0 else 1

    def _show_model_info(self):
        if not self.modelo:
            return {}
        if self.modelo in self._info_cache:
            return self._info_cache[self.modelo]
        try:
            info = ollama.show(self.modelo)
            if hasattr(info, "model_dump"):
                info = info.model_dump(by_alias=True)
            info = info if isinstance(info, dict) else {}
        except Exception as e:
            print(f"ERRO! Modelo._show_model_info {e}")
            return {}
        self._info_cache[self.modelo] = info
        return info

    @staticmethod
    def estimar_tokens(texto: str) -> int:
        if not texto:
            return 0
        return max(1, int(len(texto) / 4))

    def obter_limite_contexto(self, padrao: int = 4096) -> int:
        info = self._show_model_info()

        candidatos = []

        model_info = (info.get("model_info", {}) or {}) if isinstance(
            info, dict) else {}
        for key, value in model_info.items():
            key_lower = str(key).lower()
            if any(k in key_lower for k in ["context", "num_ctx", "max_position", "seq_length"]):
                try:
                    candidatos.append(int(value))
                except Exception:
                    pass

        parameters = info.get("parameters") or ""
        if isinstance(parameters, str):
            for match in re.findall(r"(?:num_ctx|context_length|max_context)\s+(\d+)", parameters, flags=re.IGNORECASE):
                try:
                    candidatos.append(int(match))
                except Exception:
                    pass

        options = (info.get("options", {}) or {}) if isinstance(info, dict) else {}
        if isinstance(options, dict):
            for key in ["num_ctx", "context_length", "max_context"]:
                if key in options:
                    try:
                        candidatos.append(int(options[key]))
                    except Exception:
                        pass

        validos = [c for c in candidatos if c > 256]
        if validos:
            return max(validos)
        return padrao

    def suporta_imagem(self) -> bool:
        info = self._show_model_info()

        capacidades = (info.get("capabilities", []) or []) if isinstance(info, dict) else []
        if isinstance(capacidades, list):
            caps = {str(c).lower() for c in capacidades}
            if "vision" in caps or "image" in caps or "multimodal" in caps:
                return True

        details = (info.get("details", {}) or {}) if isinstance(info, dict) else {}
        family = str(details.get("family", "")).lower()
        families = [str(f).lower() for f in (details.get("families") or [])] if isinstance(
            (details.get("families") or []), list) else []
        if any("clip" in f or "vision" in f for f in [family] + families):
            return True

        nome = str(self.modelo).lower()
        return any(v in nome for v in ["llava", "bakllava", "moondream", "vision"])

    @staticmethod
    def _dividir_em_chunks_tokens(texto: str, chunk_size: int = 800, overlap: int = 120) -> List[str]:
        palavras = texto.split()
        if not palavras:
            return []

        if len(palavras) <= chunk_size:
            return [" ".join(palavras)]

        chunks = []
        inicio = 0
        passo = max(1, chunk_size - overlap)

        while inicio < len(palavras):
            fim = min(inicio + chunk_size, len(palavras))
            chunks.append(" ".join(palavras[inicio:fim]))
            if fim >= len(palavras):
                break
            inicio += passo

        return chunks

    def _candidatos_embedding(self, embedding_model: Optional[str]) -> List[str]:
        model_name = embedding_model or self.embedding_model
        return list(dict.fromkeys([model_name, self.embedding_model]))

    def gerar_embeddings(self, textos: List[str], embedding_model: Optional[str] = None) -> List[Optional[List[float]]]:
        if not textos:
            return []
        for nome_modelo in self._candidatos_embedding(embedding_model):
            try:
                resposta = ollama.embed(model=nome_modelo, input=textos)
                embeddings = resposta.get("embeddings", []) if isinstance(
                    resposta, dict) else getattr(resposta, "embeddings", [])
                if len(embeddings) == len(textos):
                    return [list(e) for e in embeddings]
            except Exception:
                pass
        return [self.gerar_embedding(t, embedding_model) for t in textos]

    def gerar_embedding(self, texto: str, embedding_model: Optional[str] = None) -> Optional[List[float]]:
        for nome_modelo in self._candidatos_embedding(embedding_model):
            try:
                resposta = ollama.embed(model=nome_modelo, input=texto)
                embeddings = resposta.get("embeddings", []) if isinstance(
                    resposta, dict) else getattr(resposta, "embeddings", [])
                if embeddings:
                    return list(embeddings[0])
            except Exception:
                pass

            try:
                resposta = ollama.embeddings(model=nome_modelo, prompt=texto)
                embedding = resposta.get("embedding") if isinstance(
                    resposta, dict) else getattr(resposta, "embedding", None)
                if embedding:
                    return list(embedding)
            except Exception:
                pass

        return None

    @staticmethod
    def _similaridade_cosseno(v1: List[float], v2: List[float]) -> float:
        if not v1 or not v2 or len(v1) != len(v2):
            return -1.0
        a = np.asarray(v1, dtype=np.float64)
        b = np.asarray(v2, dtype=np.float64)
        normas = float(np.linalg.norm(a) * np.linalg.norm(b))
        if normas == 0:
            return -1.0
        return float(a @ b) / normas

    def _ler_arquivo_texto(self, caminho: str) -> Optional[str]:
        try:
            return Path(caminho).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                return Path(caminho).read_text(encoding="latin-1")
            except Exception as e:
                print(f"ERRO! Modelo._ler_arquivo_texto {e}")
                return None
        except Exception as e:
            print(f"ERRO! Modelo._ler_arquivo_texto {e}")
            return None

    def montar_contexto_arquivos(
        self,
        caminhos: List[str],
        pergunta: str,
        margem_resposta_tokens: int = 1200,
        chunk_size: int = 800,
        overlap: int = 120,
        top_k: int = 6,
    ) -> Tuple[str, str, int, int]:
        limite_modelo = self.obter_limite_contexto()
        orcamento_prompt = max(512, limite_modelo - margem_resposta_tokens)

        conteudos = [(c, self._ler_arquivo_texto(c)) for c in caminhos]
        conteudos = [(c, t) for c, t in conteudos if t]
        blocos = [f"Arquivo: {c}\n```\n{t}\n```" for c, t in conteudos]

        if not blocos:
            self.ultimo_contexto_stats = {
                "chunks_total": 0,
                "chunks_selecionados": 0,
                "tokens_contexto": 0,
            }
            return "", "sem_arquivos", 0, limite_modelo

        contexto_completo = "\n\n".join(blocos)
        prompt_completo = f"{pergunta}\n\n{contexto_completo}"
        tokens_prompt = self.estimar_tokens(prompt_completo)

        if tokens_prompt <= orcamento_prompt:
            self.ultimo_contexto_stats = {
                "chunks_total": 0,
                "chunks_selecionados": 0,
                "tokens_contexto": tokens_prompt,
            }
            return contexto_completo, "arquivo_inteiro", tokens_prompt, limite_modelo

        chunks_metadados = []
        for caminho, conteudo in conteudos:
            chunks = self._dividir_em_chunks_tokens(
                conteudo, chunk_size=chunk_size, overlap=overlap)
            for idx, chunk in enumerate(chunks, 1):
                chunks_metadados.append({
                    "arquivo": caminho,
                    "idx": idx,
                    "texto": chunk,
                })

        if not chunks_metadados:
            self.ultimo_contexto_stats = {
                "chunks_total": 0,
                "chunks_selecionados": 0,
                "tokens_contexto": tokens_prompt,
            }
            return contexto_completo, "fallback_completo", tokens_prompt, limite_modelo

        emb_pergunta = self.gerar_embedding(pergunta)
        if not emb_pergunta:
            selecionados = chunks_metadados[:top_k]
        else:
            embs = self.gerar_embeddings([item["texto"] for item in chunks_metadados])
            pontuados = [
                (self._similaridade_cosseno(emb_pergunta, emb) if emb else -1.0, item)
                for emb, item in zip(embs, chunks_metadados)
            ]

            pontuados.sort(key=lambda x: x[0], reverse=True)
            selecionados = [item for _, item in pontuados[:top_k]]

        contexto_chunks = []
        acumulado_tokens = self.estimar_tokens(pergunta)
        for item in selecionados:
            bloco = (
                f"Arquivo: {item['arquivo']}\n"
                f"Chunk: {item['idx']}\n"
                f"```\n{item['texto']}\n```"
            )
            custo = self.estimar_tokens(bloco)
            if acumulado_tokens + custo > orcamento_prompt and contexto_chunks:
                break
            contexto_chunks.append(bloco)
            acumulado_tokens += custo

        if not contexto_chunks:
            item = selecionados[0]
            contexto_chunks.append(
                f"Arquivo: {item['arquivo']}\nChunk: {item['idx']}\n```\n{item['texto']}\n```"
            )

        self.ultimo_contexto_stats = {
            "chunks_total": len(chunks_metadados),
            "chunks_selecionados": len(contexto_chunks),
            "tokens_contexto": acumulado_tokens,
        }

        return "\n\n".join(contexto_chunks), "rag_chunks", acumulado_tokens, limite_modelo

    def enviar_mensagem(self, mensagem, imagens=None):
        try:
            partes_resposta = []
            ultima_parte = None
            mensagem_usuario = {'role': 'user', 'content': f'{mensagem}'}
            if imagens:
                mensagem_usuario['images'] = imagens if isinstance(imagens, list) else [imagens]
            resposta = ollama.chat(
                model=self.modelo,
                messages=[mensagem_usuario],
                stream=True,
            )

            for parte in resposta:
                ultima_parte = parte
                conteudo = ""

                if isinstance(parte, dict):
                    message = parte.get("message", {})
                    if isinstance(message, dict):
                        conteudo = message.get("content", "") or ""
                else:
                    message_obj = getattr(parte, "message", None)
                    if message_obj is not None:
                        conteudo = getattr(message_obj, "content", "") or ""

                if conteudo:
                    partes_resposta.append(conteudo)

            self.ultima_metrica = self._extrair_metricas_ollama(ultima_parte)

            return "".join(partes_resposta)
        except Exception as e:
            print(f"ERRO! Modelo.enviar_mensagem {e}")
            self.ultima_metrica = {}
            return None

    @staticmethod
    def _extrair_metricas_ollama(parte) -> dict:
        if not parte:
            return {}

        campos = [
            "prompt_eval_count",
            "eval_count",
            "prompt_eval_duration",
            "eval_duration",
            "total_duration",
        ]

        if isinstance(parte, dict):
            valores = {campo: parte.get(campo) for campo in campos}
        else:
            valores = {campo: getattr(parte, campo, None) for campo in campos}
        return {campo: valor for campo, valor in valores.items() if valor is not None}

    def enviar_mensagem_sync(self, mensagem, caminho_image=None):
        return self.enviar_mensagem(mensagem, caminho_image)
