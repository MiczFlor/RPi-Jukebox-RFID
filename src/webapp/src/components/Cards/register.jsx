import { useContext, useEffect, useState } from 'react';
import { omit } from 'ramda';
import { useTranslation } from 'react-i18next';

import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import CardsForm from './form';
import { useLocation } from 'react-router-dom';

const CardsRegister = () => {
  const { t } = useTranslation();
  const {
    state: { 'rfid.card_id': swipedCardId },
    setState
  } = useContext(PubSubContext);
  const { state: locationState } = useLocation();
  const { registerCard } = locationState || {};

  const [cardId, setCardId] = useState(undefined);
  const [actionData, setActionData] = useState(registerCard?.actionData || {});
  // The nickname belongs to one card: swiping another card must not carry it over
  const [named, setNamed] = useState({
    cardId: registerCard?.cardId,
    nickname: registerCard?.nickname,
  });
  const nickname = named.cardId === cardId ? named.nickname : undefined;

  useEffect(() => {
    setState(state => (omit(['rfid.card_id'], state)));
  }, [setState]);

  useEffect(() => {
    setCardId(swipedCardId || registerCard?.cardId);
  }, [registerCard, swipedCardId])

  useEffect(() => {
    if (!cardId) return undefined;
    let isCurrent = true;

    const loadNickname = async () => {
      const { result } = await request('cardsList');
      if (!isCurrent || !result) return;

      setNamed(current => (
        current.cardId === cardId && current.nickname !== undefined
          ? current
          : { cardId, nickname: result[cardId]?.nickname || '' }
      ));
    };

    loadNickname();
    return () => {
      isCurrent = false;
    };
  }, [cardId]);

  return (
    <CardsForm
      title={t('cards.register.register-card')}
      cardId={cardId}
      actionData={actionData}
      setActionData={setActionData}
      nickname={nickname}
      setNickname={value => setNamed({ cardId, nickname: value })}
    />
  );
};

export default CardsRegister;
