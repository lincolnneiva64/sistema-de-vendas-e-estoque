"""Database invariants for explicitly opted-in products only."""
SQL = """
CREATE FUNCTION public.estoque_fisico_imutavel_fn() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
 RAISE EXCEPTION 'Auditoria fisica imutavel';
END $$;
CREATE TRIGGER estoque_fisico_evento_imutavel BEFORE UPDATE OR DELETE
 ON public.estoque_eventoestoquefisico FOR EACH ROW
 EXECUTE FUNCTION public.estoque_fisico_imutavel_fn();

CREATE FUNCTION public.estoque_fisico_saldo_fn() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
 IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Caracteristica fisica auditada nao pode ser apagada'; END IF;
 IF NEW.produto_id <> OLD.produto_id OR NEW.fator <> OLD.fator OR NEW.unidade <> OLD.unidade
    OR NEW.autorizado_por_id <> OLD.autorizado_por_id OR NEW.justificativa <> OLD.justificativa
    OR NEW.versao <> OLD.versao + 1 OR NOT EXISTS (
      SELECT 1 FROM public.estoque_eventoestoquefisico e WHERE e.controle_id=NEW.produto_id
      AND e.versao=NEW.versao AND e.antes IS NOT DISTINCT FROM OLD.saldo
      AND e.depois IS NOT DISTINCT FROM NEW.saldo) THEN
   RAISE EXCEPTION 'Saldo fisico exige evento compativel';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER estoque_fisico_saldo_protegido BEFORE UPDATE OR DELETE
 ON public.estoque_estoquefisicoindivisivel FOR EACH ROW
 EXECUTE FUNCTION public.estoque_fisico_saldo_fn();

CREATE FUNCTION public.estoque_fisico_produto_fn() RETURNS trigger
LANGUAGE plpgsql AS $$ DECLARE c record; BEGIN
 SELECT * INTO c FROM public.estoque_estoquefisicoindivisivel WHERE produto_id=OLD.id;
 IF NOT FOUND THEN RETURN NEW; END IF;
 IF NEW.unidade_venda_1 IS DISTINCT FROM OLD.unidade_venda_1
  OR NEW.unidade_venda_2 IS DISTINCT FROM OLD.unidade_venda_2
  OR NEW.unidade_compra IS DISTINCT FROM OLD.unidade_compra
  OR NEW.fator_conversao IS DISTINCT FROM OLD.fator_conversao
  OR NEW.vende_fracionado IS DISTINCT FROM OLD.vende_fracionado THEN
  RAISE EXCEPTION 'Alteracao estrutural exige revisao da caracteristica fisica';
 END IF;
 IF NEW.quantidade IS DISTINCT FROM OLD.quantidade AND NOT EXISTS (
  SELECT 1 FROM public.estoque_eventoestoquefisico e
  WHERE e.id::text=current_setting('estoque.evento_fisico',true)
    AND e.controle_id=OLD.id AND e.versao=c.versao
    AND e.base_antes IS NOT DISTINCT FROM OLD.quantidade
    AND e.base_depois IS NOT DISTINCT FROM NEW.quantidade
    AND e.depois=c.saldo AND NEW.quantidade=round(c.saldo::numeric/c.fator,3)) THEN
  RAISE EXCEPTION 'Movimentacao exige saldo fisico exato auditado';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER estoque_fisico_produto_protegido BEFORE UPDATE ON public.estoque_produto
 FOR EACH ROW EXECUTE FUNCTION public.estoque_fisico_produto_fn();
"""

REVERSE = """
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM public.estoque_estoquefisicoindivisivel) THEN
  RAISE EXCEPTION 'Reversao exige plano para preservar os saldos fisicos e sua auditoria';
 END IF;
END $$;
DROP TRIGGER estoque_fisico_produto_protegido ON public.estoque_produto;
DROP TRIGGER estoque_fisico_saldo_protegido ON public.estoque_estoquefisicoindivisivel;
DROP TRIGGER estoque_fisico_evento_imutavel ON public.estoque_eventoestoquefisico;
DROP FUNCTION public.estoque_fisico_produto_fn();
DROP FUNCTION public.estoque_fisico_saldo_fn();
DROP FUNCTION public.estoque_fisico_imutavel_fn();
"""
